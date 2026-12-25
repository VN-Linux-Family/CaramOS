#!/usr/bin/env python3
"""file-owners: which package owns each path in an ISO's root file system (docs/caramos-1.7-packages, phase 0).

`file_owners.py ISO PATHS_FILE [--work DIR]` copies /casper/filesystem.squashfs out of the ISO with osirrox,
lists it with `unsquashfs -lls`, extracts only var/lib/dpkg, and prints one TSV row per path of PATHS_FILE:
its kind in the image (f file, d directory, l symlink, - absent), the packages whose info/*.list name it, whether
it is a conffile (info/*.conffiles) and which package diverts it (the diversions file, `local` for
`dpkg-divert --local`). A path below a symlinked directory is looked up where the link leads, as the kernel would.
No root is needed.

PATHS_FILE holds one absolute path per line; `#` at the start of a line or after a blank starts a comment, blank
lines are skipped. Without --work the
copied image goes into a temporary directory that is removed at the end; with --work it stays there, and the next
run on the same ISO (same path, size and time) reuses it. Another ISO, or a copy that was cut short, is extracted
again.

Nothing here runs on users' machines.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
# How much of a failed tool's stderr is shown: osirrox prints about ten lines, the reason last.
STDERR_LINES = 12
# Written into --work after a complete extraction: which ISO the copy comes from.
STAMP = "source.json"
# In PATHS_FILE: a "#" inside a path is part of the path.
COMMENT = re.compile(r"(?:^|\s)#")
TSV_HEADER = ("path", "kind", "owners", "conffile", "diverted_by")


@dataclass(frozen=True)
class Row:
    path: str
    kind: str
    owners: list[str]
    conffile: bool
    diverted_by: str | None


# --- reading the image ------------------------------------------------------------------------------------------


class ExtractionError(RuntimeError):
    """osirrox or unsquashfs failed; the message ends with its stderr."""


def _tool(cmd: list[str], run: Callable[..., Any] = subprocess.run) -> str:
    """Run osirrox or unsquashfs and return its stdout; when it fails, say why with the end of its stderr. What
    unsquashfs warns about while it succeeds goes to this script's stderr; osirrox prints progress there."""
    try:
        result = run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
    except subprocess.CalledProcessError as error:
        lines = [line.rstrip() for line in (error.stderr or "").splitlines() if line.strip()][-STDERR_LINES:]
        reason = "\n".join(["", *(f"  {line}" for line in lines)]) if lines else " (nothing on stderr)"
        raise ExtractionError(f"{cmd[0]} exited {error.returncode}:{reason}") from error
    if cmd[0] == "unsquashfs" and result.stderr:
        sys.stderr.write(result.stderr)
    return result.stdout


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
    return parse_listing(_tool(["unsquashfs", "-lls", "-d", LISTING_ROOT, str(squashfs)]))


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
    """Diverted path -> (divert-to, package), from the three-line records of the diversions file. ValueError for a
    file that ends in the middle of a record, as dpkg refuses it."""
    path = admindir / "diversions"
    if not path.exists():
        return {}
    lines = path.read_text(errors="replace").splitlines()
    if len(lines) % 3:
        raise ValueError(f"{path}: {len(lines)} lines, not three per diversion: the file is cut short")
    return {lines[i]: (lines[i + 1], lines[i + 2]) for i in range(0, len(lines), 3)}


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
        entry = COMMENT.split(line, maxsplit=1)[0].strip()
        if not entry:
            continue
        if not entry.startswith("/"):
            raise ValueError(f"{path}, line {number}: {entry} is not an absolute path")
        paths.setdefault(entry)
    return list(paths)


# --- command line -----------------------------------------------------------------------------------------------


def _image_stamp(iso: Path) -> dict[str, object]:
    """What identifies the ISO a work directory was filled from."""
    info = iso.stat()
    return {"iso": str(iso.resolve()), "size": info.st_size, "mtime_ns": info.st_mtime_ns}


def _remove(path: Path) -> None:
    """Delete a file or a tree, whatever the modes of its folders (osirrox and unsquashfs keep the image's)."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        os.chmod(path, stat.S_IRWXU)
        for directory, names, _ in os.walk(path):
            for name in names:  # before os.walk opens them
                folder = os.path.join(directory, name)
                if not os.path.islink(folder):
                    os.chmod(folder, stat.S_IRWXU)
        shutil.rmtree(path)


def _extract_image(iso: Path, work: Path, run: Callable[..., Any] = subprocess.run) -> tuple[Path, Path]:
    """Copy the squashfs out of the ISO and unpack its dpkg database, unless the work directory already holds them
    for this very ISO (same path, size and time, recorded in STAMP after both steps succeeded)."""
    squashfs, root, stamp_file = work / "filesystem.squashfs", work / "root", work / STAMP
    partial, partial_root = work / "filesystem.squashfs.part", work / "root.part"
    admindir = root / "var/lib/dpkg"
    stamp = _image_stamp(iso)
    try:
        cached = json.loads(stamp_file.read_text()) == stamp
    except (OSError, ValueError):
        cached = False
    if cached and squashfs.is_file() and admindir.is_dir():
        return squashfs, admindir
    # Another ISO, a changed one, or a run cut short: start again from nothing.
    work.mkdir(parents=True, exist_ok=True)
    for leftover in (stamp_file, squashfs, root, partial, partial_root):
        _remove(leftover)
    _tool(["osirrox", "-indev", str(iso), "-extract", SQUASHFS_IN_ISO, str(partial)], run)
    partial.rename(squashfs)
    _tool(["unsquashfs", "-q", "-no-xattrs", "-d", str(partial_root), str(squashfs), "var/lib/dpkg"], run)
    partial_root.rename(root)
    stamp_file.write_text(json.dumps(stamp) + "\n")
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
    except (OSError, ValueError, ExtractionError) as error:
        print(f"file-owners: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
