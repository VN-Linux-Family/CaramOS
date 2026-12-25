#!/usr/bin/env python3
"""Every source package of ours that the computers of one Ubuntu series get from a CaramOS PPA, made of packages/.

    series_list.py [--series resolute] [--image NAME=FILE]... [--sizes FILE]... [--tsv]

One line each: source, version, folder, the images that hold it, what else of ours has to be on the PPA before it, the size
of its .deb files. The order is that of the chain (release.py). Nothing is asked from the network.

--image: the packages of an image, one line each, name and version with a TAB between: casper/filesystem.manifest of an ISO,
or what dpkg-query says. Exit 1 when it holds a package of ours that the list lacks: its computers would never get an update
of it. `iso_image.py check-root` asks the same of every ISO that is built.
--sizes: text with lines `DEB <bytes> <file>.deb`, as a build log has them.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves this folder out
import ppa  # noqa: E402

TOP = Path(__file__).resolve().parents[2]
tool = ppa._list_tool
# source -> what has to be on the PPA first, and why. test_series_list.py reads debian/control for the rest.
BEFORE = {
    "fcitx5-lotus": {"fcitx5": "it is built with libfcitx5core-dev"},
    "xfce4-caramos-plugin": {"xfce4-panel": "it is built with libxfce4panel-2.0-dev"},
    "xfce4-docklike-plugin": {"xfce4-panel": "it is built with libxfce4panel-2.0-dev"},
    "caramos-ky-so": {"opensc": "it asks for our opensc by its exact version"},
    "caramos-desktop": {"caramos-artwork": "its packages depend on it"},
    "caramos-ota": {"caramos-desktop": "computers update when it is there, so it goes last"},
}
LAST = ("caramos-artwork", "caramos-desktop", "caramos-ota")


class Row(NamedTuple):
    source: str
    version: str
    folder: str
    binaries: tuple[str, ...]
    before: tuple[str, ...]
    waits: str       # why it goes nowhere yet (WAITING)
    unreleased: bool


def rows(top: Path, series: ppa.Series) -> list[Row]:
    """What is sent for `series`, in the order of the chain, and at the end what waits for the owner."""

    top = Path(top)
    found: dict[str, Row] = {}
    waiting = dict(tool.waiting(top, series))
    entries = [tool._debian_folder(top, top / "packages" / name) for name in sorted(tool.OWN_RELEASE)]
    entries += [there for entry in tool._own_folders(top, True) if (there := tool.in_series(top, entry, series))]
    for entry in entries:
        version = entry.version
        if entry.source in tool.OWN_RELEASE and series.ubuntu not in entry.distributions:
            version += series.version_suffix
        if entry.source in found and ppa.compare_versions(version, found[entry.source].version) <= 0:
            continue
        found[entry.source] = Row(entry.source, version, entry.path, tuple(tool.binaries_of(entry, {})),
                                  tuple(BEFORE.get(entry.source, ())), waiting.get(entry.path, ""), not entry.released)

    def place(row: Row) -> tuple:
        chain = LAST.index(row.source) + 1 if row.source in LAST else 0
        return bool(row.waits), chain, bool(row.before), row.source
    return sorted(found.values(), key=place)


def read_image(path: Path) -> dict[str, str]:
    packages: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        words = line.split("\t")
        if len(words) > 1 and words[1]:
            packages[words[0].split(":")[0]] = words[1]
    if not packages:
        raise SystemExit(f"{path}: no line with a package and its version")
    return packages


def read_sizes(paths: list[Path]) -> dict[str, int]:
    text = "\n".join(Path(path).read_text(encoding="utf-8", errors="replace") for path in paths)
    return {name: int(size) for size, name in re.findall(r"^DEB (\d+) ([^_\s]+)_\S+\.deb$", text, re.MULTILINE)}


def lacking(top: Path, series: ppa.Series, images: Mapping[str, Mapping[str, str]]) -> list[str]:
    return [f"{image}: {name} {packages[name]} is ours, and the list for {series.ubuntu} lacks it"
            for image, packages in images.items() for name in tool.not_sent(top, series, packages)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--series", default="resolute", choices=sorted(ppa.BY_UBUNTU))
    parser.add_argument("--image", action="append", default=[], metavar="NAME=FILE")
    parser.add_argument("--sizes", action="append", default=[], type=Path, metavar="FILE")
    parser.add_argument("--tsv", action="store_true", help="TABs between the columns, no words after the table")
    args = parser.parse_args(argv)
    series = ppa.BY_UBUNTU[args.series]
    images = {name: read_image(Path(path)) for name, _, path in (word.partition("=") for word in args.image)}
    sizes = read_sizes(args.sizes)
    table = [("source", "version", "folder", "in image", "after", "MB")]
    listed = rows(TOP, series)
    for row in listed:
        inside = [name for name, packages in images.items() if packages.keys() & set(row.binaries)]
        size = sum(sizes.get(name, 0) for name in row.binaries)
        table.append((row.source, row.version, row.folder.removeprefix("packages/"),
                      ("+".join(inside) or "no") if images else "?", "+".join(row.before) or "-",
                      f"{size / 1e6:.1f}" if size else "?"))
    widths = [max(len(line[column]) for line in table) for column in range(len(table[0]))]
    for line in table:
        print("\t".join(line) if args.tsv else "  ".join(map(str.ljust, line, widths)).rstrip())
    if not args.tsv:
        print(f"{len(listed)} source packages for {series.ubuntu}")
        for row in listed:
            if row.waits:
                print(f"goes nowhere yet: {row.source}: {row.waits}")
            elif row.unreleased:
                print(f"UNRELEASED: {row.folder}: the chain leaves it out until its changelog says {ppa.OLDEST.ubuntu}")
    wrong = lacking(TOP, series, images)
    for line in wrong:
        print(f"series_list.py: {line}", file=sys.stderr)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
