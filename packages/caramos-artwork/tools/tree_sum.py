#!/usr/bin/env python3
"""One sum for everything below a folder, to compare a tree with an ISO's or a version with its content.

  tree_sum.py ROOT FOLDER          the sum of ROOT/FOLDER, as in vendor.py's table
  tree_sum.py --all ROOT [FOLDER]  the Lotus links too; without FOLDER: the content sum of the package unpacked in
                                   ROOT, the one debian/content-history has per version. It counts everything a
                                   person gets: fonts, icons and themes with the mode of each file and folder, and
                                   the papers the package is built from: debian/control, copyright, rules and
                                   source/format of this source package

The sum is the sha256 of one line per file, `f <sha256> <path>`, and per link, `l <target> <path>`, sorted by the bytes
of the path, each ending in a newline. Paths are relative to ROOT. The content sum adds the mode in octal to each file's
line, `f <mode> <sha256> <path>`, and has one line per folder, `d <mode> <path>`; the papers' lines carry no mode. The
tree sums, those of vendor.py's table and of the tests, stay without modes. A link's target is resolved in text to an absolute
path, because debhelper rewrites links between relative and absolute. Two things are left out: icon-theme.cache, which
every machine makes itself, and, without --all, fcitx-lotus* in the Tela folders: links CaramOS added, not Tela's.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import posixpath
import re
import stat
from pathlib import Path

CACHE = "icon-theme.cache"
LOTUS = re.compile(r"(^|/)Tela-circle(-light|-dark)?/(.*/)?fcitx-lotus[^/]*$")
DEBIAN = Path(__file__).resolve().parents[1] / "debian"
CONTENT = ("usr/share/fonts", "usr/share/icons", "usr/share/themes")  # what the package installs, but for its papers
# Read from debian/ (in the .deb, control also has the version): what decides the package besides its trees.
PAPERS = ("control", "copyright", "rules", "source/format")


def _lines(root: Path, folder: str, everything: bool, modes: bool = False) -> list[tuple[bytes, bytes]]:
    if not (root / folder).is_dir():
        raise FileNotFoundError(f"{root / folder}: no such folder")
    found = []
    for where, folders, files in os.walk(root / folder):
        for name in (*folders, *files):
            full = os.path.join(where, name)
            path = os.path.relpath(full, root)
            if name == CACHE or (not everything and LOTUS.search(path)):
                continue
            mode = f"{stat.S_IMODE(os.lstat(full).st_mode):04o} " if modes else ""
            if os.path.islink(full):
                target = posixpath.normpath(posixpath.join("/", posixpath.dirname(path), os.readlink(full)))
                line = f"l {target} {path}\n"
            elif os.path.isfile(full):
                line = f"f {mode}{hashlib.sha256(Path(full).read_bytes()).hexdigest()} {path}\n"
            elif modes and os.path.isdir(full):
                line = f"d {mode}{path}\n"
            else:
                continue
            found.append((os.fsencode(path), os.fsencode(line)))
    return found


def _digest(lines: list[tuple[bytes, bytes]]) -> str:
    return hashlib.sha256(b"".join(line for _, line in sorted(lines))).hexdigest()


def tree_sum(root: Path, folder: str, *, everything: bool = False) -> str:
    return _digest(_lines(root, folder, everything))


def content_sum(root: Path, debian: Path = DEBIAN) -> str:
    lines = [line for folder in CONTENT for line in _lines(root, folder, True, modes=True)]
    for name in PAPERS:
        path = f"debian/{name}"
        lines.append((path.encode(), f"f {hashlib.sha256((debian / name).read_bytes()).hexdigest()} {path}\n".encode()))
    return _digest(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="count the Lotus links too")
    parser.add_argument("root", type=Path)
    parser.add_argument("folder", nargs="?")
    args = parser.parse_args()
    if args.folder is None and not args.all:
        parser.error("FOLDER is missing (only --all works without)")
    try:
        print(content_sum(args.root) if args.folder is None
              else tree_sum(args.root, args.folder, everything=args.all))
    except FileNotFoundError as error:
        parser.exit(1, f"tree_sum.py: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
