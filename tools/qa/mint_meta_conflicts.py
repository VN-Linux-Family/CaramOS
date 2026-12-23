#!/usr/bin/python3 -I
"""Does a CaramOS package stand against something that mint-meta-cinnamon or mint-meta-xfce needs? (TC-CONV-12)

A CaramOS computer keeps Linux Mint's metapackage, and gets its updates from Mint. A package of CaramOS that `Conflicts`
with, or `Breaks`, one that the metapackage depends on would make apt take the metapackage away, or never install ours.

    python3 -I tools/qa/mint_meta_conflicts.py [--available FILE] [--mirror http://packages.linuxmint.com] [--dist zena] OURS...

OURS: .deb files, folders of them, or `Packages` files of a repository. The other side is Mint's signed index
(mint_archive.py): what the two metapackages depend on, and on what that depends, as far as Mint itself ships it. A
package of Ubuntu is known by its name there, and what it needs in turn is not looked at. With --available, a list with
everything (`apt-cache dumpavail` on a Mint machine), Ubuntu's packages are followed too.

Looked at in both directions, also through `Provides`, with the versions of today. Of `a | b` the first one that there is
counts, as apt takes it. Exit 0: nothing stands against anything. Exit 1: one line for each relation that does. Exit 2:
something could not be read, or a metapackage is not in the list.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I leaves it out

import mint_archive

METAPACKAGES = ("mint-meta-cinnamon", "mint-meta-xfce")
AGAINST = ("Conflicts", "Breaks")
USER_AGENT = "mint-meta-conflicts/1"
RELATION_RE = re.compile(r"^([a-z0-9][a-z0-9+.-]*)(?::[a-z0-9-]+)?\s*(?:\(\s*(<<|<=|=|>=|>>)\s*([^)\s]+)\s*\))?")

Package = dict[str, str]  # the fields of its stanza


class CheckError(Exception):
    """Something could not be read, so there is no answer."""


class Relation(NamedTuple):
    name: str
    operator: str  # "" without a version
    version: str

    def __str__(self) -> str:
        return f"{self.name} ({self.operator} {self.version})" if self.operator else self.name


def relations(field: str) -> list[list[Relation]]:
    """The groups of a relationship field, each with its alternatives."""

    groups = []
    for group in filter(None, (item.strip() for item in field.split(","))):
        found = [RELATION_RE.match(alternative.strip()) for alternative in group.split("|")]
        if not all(found):
            raise CheckError(f"not a relation: {group}")
        groups.append([Relation(match[1], match[2] or "", match[3] or "") for match in found if match])
    return groups


def compare(left: str, operator: str, right: str) -> bool:
    return subprocess.run(["dpkg", "--compare-versions", left, operator, right], check=False).returncode == 0


def names(package: Package) -> list[tuple[str, str]]:
    """(name, version) of a package and of all that it provides; "" for a name that it provides without a version."""

    provided = [group[0] for group in relations(package.get("Provides", ""))]
    return [(package["Package"], package["Version"]), *((relation.name, relation.version) for relation in provided)]


def meets(relation: Relation, package: Package) -> bool:
    return any(relation.name == name and (not relation.operator or bool(version)
               and compare(version, relation.operator, relation.version)) for name, version in names(package))


def newest(packages: Iterable[Package]) -> dict[str, Package]:
    found: dict[str, Package] = {}
    for package in packages:
        old = found.get(package["Package"])
        if old is None or compare(package["Version"], "gt", old["Version"]):
            found[package["Package"]] = package
    return found


def needed(available: dict[str, Package], metapackage: str) -> dict[str, Package]:
    """The metapackage and all that it needs, name -> package. One that is not in `available` has a name and no more."""

    if metapackage not in available:
        raise CheckError(f"{metapackage} is not in the list of packages")
    providers: dict[str, str] = {}
    for name, package in available.items():
        for provided, _ in names(package)[1:]:
            providers.setdefault(provided, name)
    found: dict[str, Package] = {}
    waiting = [metapackage]
    while waiting:
        name = waiting.pop()
        if name in found:
            continue
        package = found[name] = available.get(name, {"Package": name, "Version": ""})
        for field in ("Pre-Depends", "Depends"):
            for group in relations(package.get(field, "")):
                known = [r.name if r.name in available else providers.get(r.name) for r in group]
                waiting.append(next(filter(None, known), group[0].name))
    return found


def against(one: Package, other: Package) -> list[str]:
    """What `one` says against `other`, a line each. No package stands against itself, whatever it provides."""

    if one["Package"] == other["Package"]:
        return []
    return [f"{one['Package']} {one['Version']}: {field}: {relation}"
            for field in AGAINST for group in relations(one.get(field, "")) for relation in group
            if (other["Version"] and meets(relation, other)) or (not other["Version"] and relation.name == other["Package"])]


def check(ours: Iterable[Package], available: dict[str, Package]) -> list[str]:
    """One line for each relation between a package of ours and one that a metapackage needs."""

    ours = list(ours)
    own = {package["Package"] for package in ours}
    lines = []
    for metapackage in METAPACKAGES:
        for name, package in sorted(needed(available, metapackage).items()):
            for mine in ours:
                found = against(mine, package) + ([] if name in own else against(package, mine))
                lines += [f"{line} (needed by {metapackage}: {name} {package['Version']})".replace(" )", ")") for line in found]
    return lines


def read_ours(paths: Iterable[Path]) -> list[Package]:
    """The packages of .deb files, folders of them and Packages files."""

    texts = []
    for path in paths:
        debs = sorted(path.glob("*.deb")) if path.is_dir() else [path] if path.suffix == ".deb" else None
        if debs is None:
            texts.append(path.read_text(encoding="utf-8"))
        elif not debs:
            raise CheckError(f"no .deb in {path}")
        for deb in debs or ():
            run = subprocess.run(["dpkg-deb", "-f", str(deb)], capture_output=True, text=True, check=False)
            if run.returncode:
                raise CheckError(f"{deb}: {run.stderr.strip()}")
            texts.append(run.stdout)
    found = [package for text in texts for package in mint_archive.stanzas(text)]
    if not found:
        raise CheckError("no package of ours")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ours", nargs="+", type=Path)
    parser.add_argument("--available", type=Path, help="a list with everything, instead of Mint's index")
    parser.add_argument("--mirror", default="http://packages.linuxmint.com")
    parser.add_argument("--dist", default="zena")
    args = parser.parse_args(argv)
    try:
        ours = read_ours(args.ours)
        if args.available:
            texts = [args.available.read_text(encoding="utf-8")]
        else:
            index = mint_archive.dist(args.mirror, args.dist, lambda url: mint_archive.fetch(url, USER_AGENT))
            print(f"Index: Mint {args.dist}, {index.fields.get('Date', 'no date')}")
            texts = list(index.packages.values())
        available = newest(package for text in texts for package in mint_archive.stanzas(text))
        for metapackage in METAPACKAGES:
            needs = needed(available, metapackage)
            print(f"{metapackage} {needs[metapackage]['Version']}: {len(needs)} packages, "
                  f"{sum(not package['Version'] for package in needs.values())} known by name only")
        lines = check(ours, available)
    except (CheckError, mint_archive.ReleaseError, *mint_archive.BROKEN_DOWNLOAD) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    said = [f"{package['Package']}: {field}: {package[field]}" for package in ours for field in AGAINST if package.get(field)]
    print(f"{len(ours)} packages of ours; what they say against others: {'; '.join(said) or 'nothing'}")
    print("\n".join(lines) or "Nothing stands against what the metapackages need.")
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())
