#!/usr/bin/env python3
"""Are two builds of a package the same, apart from what may differ? (docs/code-organisation, plan A1; README.md here)

The proof for a change of the source tree that no computer may notice: build the package before and after, then

  same_deb.py OLD.deb NEW.deb [--allow PATH]...      everything is equal, apart from the content of the files named
  same_deb.py --union OLD.deb NEW1.deb NEW2.deb ...  one package was split: the new ones together equal the old one

Compared are each path with its type, mode, owner, link target and the sha256 of its content, the control fields, the
conffiles, the triggers and the maintainer scripts. With --union the files, the conffiles and the triggers of the new
packages are taken together, and a file in two of them is a difference; the fields and the scripts of each package are
printed for the reader and do not count. --added PATH names a path that only the new packages have. A path that is gone,
or has another type, mode, owner or link target, is always a difference. Never compared: times, the compression, and
md5sums, which repeats the files. Nothing is unpacked to the disk.

Python 3.12, standard library only; needs dpkg-deb. Exit 0 the same, 1 different, 2 a package that cannot be read or a
bad argument.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

TYPES = {
    tarfile.REGTYPE: "file", tarfile.AREGTYPE: "file", tarfile.DIRTYPE: "folder", tarfile.SYMTYPE: "link",
    tarfile.LNKTYPE: "hard link", tarfile.CHRTYPE: "character device", tarfile.BLKTYPE: "block device",
    tarfile.FIFOTYPE: "pipe",
}
LISTS = ("conffiles", "triggers")
DERIVED = ("control", "md5sums")  # control is compared field by field, md5sums says nothing that the files do not


class Unreadable(ValueError):
    """The file is no whole .deb."""


@dataclass
class Package:
    path: Path
    fields: dict[str, str] = field(default_factory=dict)
    members: dict[str, dict[str, str]] = field(default_factory=dict)  # of the control archive: scripts, conffiles, ...
    lists: dict[str, frozenset[str]] = field(default_factory=dict)
    files: dict[str, dict[str, str]] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.fields.get("Package", self.path.name)


def _path(name: str) -> str:
    """The path as it is written here: no ./ or / in front, none behind; the top folder is '.'."""
    return name.removeprefix("./").strip("/") or "."


def _tar_members(deb: Path, what: str) -> Iterator[tuple[tarfile.TarInfo, tarfile.TarFile]]:
    """The members of the tar archive that `dpkg-deb WHAT deb` writes, read as it comes."""
    with tempfile.TemporaryFile() as errors:
        with subprocess.Popen(["dpkg-deb", what, str(deb)], stdout=subprocess.PIPE, stderr=errors) as run:
            problem = ""
            try:
                with tarfile.open(fileobj=run.stdout, mode="r|") as archive:
                    for member in archive:
                        yield member, archive
                while run.stdout.read(1 << 16):  # the padding; dpkg-deb must be able to end
                    pass
            except (tarfile.TarError, EOFError) as error:
                problem = str(error)
        errors.seek(0)
        said = errors.read().decode("utf-8", "replace").strip()
    if run.returncode or problem:
        raise Unreadable(f"{deb}: {said or problem}")


def _parse_control(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    name = ""
    for line in text.splitlines():
        if line[:1] in (" ", "\t"):
            fields[name] = f"{fields.get(name, '')}\n{line}"
        elif ":" in line:
            name, _, value = line.partition(":")
            fields[name] = value.strip()
    return fields


def read(deb: Path) -> Package:
    package = Package(deb)
    for member, archive in _tar_members(deb, "--ctrl-tarfile"):
        name = _path(member.name)
        if not member.isfile():
            continue
        data = archive.extractfile(member).read()
        if name == "control":
            package.fields = _parse_control(data.decode("utf-8", "replace"))
        elif name in LISTS:
            lines = data.decode("utf-8", "replace").splitlines()
            package.lists[name] = frozenset(line.strip() for line in lines if line.strip())
        elif name not in DERIVED:
            package.members[name] = {"mode": f"{member.mode:04o}", "content": hashlib.sha256(data).hexdigest()}
    for member, archive in _tar_members(deb, "--fsys-tarfile"):
        name = _path(member.name)
        if name in package.files:
            raise Unreadable(f"{deb}: {name} is in it twice")
        entry = {
            "type": TYPES.get(member.type, repr(member.type)),
            "mode": f"{member.mode:04o}",
            "owner": f"{member.uname}:{member.gname} ({member.uid}:{member.gid})",
        }
        if member.issym() or member.islnk():
            entry["link target"] = member.linkname
        elif member.isdev() and not member.isfifo():
            entry["device"] = f"{member.devmajor}:{member.devminor}"
        elif member.isfile():
            entry["content"] = hashlib.file_digest(archive.extractfile(member), "sha256").hexdigest()
        package.files[name] = entry
    return package


def _entry_difference(old: dict[str, str], new: dict[str, str], but: str = "") -> str:
    """What differs between two entries apart from the key `but`, '' for nothing. Another type explains the rest."""
    keys = ["type"] if old.get("type") != new.get("type") else [*old, *(key for key in new if key not in old)]
    return ", ".join(f"{key} {old.get(key)} -> {new.get(key)}" for key in keys
                     if key != but and old.get(key) != new.get(key))


def _table_differences(old: dict[str, dict[str, str]], new: dict[str, dict[str, str]]) -> dict[str, str]:
    """name -> what is wrong with it, for each name that is not the same on both sides."""
    found = {}
    for name in sorted(old.keys() | new.keys()):
        if name not in new:
            found[name] = "only in the old"
        elif name not in old:
            found[name] = "only in the new"
        elif difference := _entry_difference(old[name], new[name]):
            found[name] = difference
    return found


def _together(packages: list[Package]) -> tuple[dict[str, dict[str, str]], list[str]]:
    """The files of the packages as one table, and a line for each path that two of them must not share."""
    files: dict[str, dict[str, str]] = {}
    first: dict[str, str] = {}
    problems = []
    for package in packages:
        for name, entry in package.files.items():
            if name not in files:
                files[name], first[name] = entry, package.name
                continue
            both = f"{first[name]} and {package.name}"
            if entry["type"] != "folder" or files[name]["type"] != "folder":
                problems.append(f"{name}: in {both}")
            elif difference := _entry_difference(files[name], entry):
                problems.append(f"{name}: not the same folder in {both}: {difference}")
    return files, problems


def compare_packages(old: list[Package], new: list[Package], allow: frozenset[str] = frozenset(),
                     added: frozenset[str] = frozenset()) -> list[str]:
    """compare() for packages that are read already."""
    allowed, expected = ({_path(name) for name in names} for names in (allow, added))
    old_files, problems = _together(old)
    new_files, more = _together(new)
    if unknown := sorted(allowed - old_files.keys() - new_files.keys()):
        raise ValueError(f"allowed, but in none of the packages: {', '.join(unknown)}")
    if wrong := sorted(expected - (new_files.keys() - old_files.keys())):
        raise ValueError(f"added, but not a path that only the new side has: {', '.join(wrong)}")
    problems += more
    files = _table_differences(old_files, new_files)
    for name, difference in files.items():
        if name in allowed and name in old_files and name in new_files:
            difference = _entry_difference(old_files[name], new_files[name], but="content")
        if difference and name not in expected:
            problems.append(f"{name}: {difference}")
    for kind in LISTS:
        before = frozenset().union(*(package.lists.get(kind, frozenset()) for package in old))
        after = frozenset().union(*(package.lists.get(kind, frozenset()) for package in new))
        problems += [f"{kind}: only in the old: {line}" for line in sorted(before - after)]
        problems += [f"{kind}: only in the new: {line}" for line in sorted(after - before)]
    if len(old) == len(new) == 1:
        # dpkg-deb counts Installed-Size from the files, so a difference that is excused may change it.
        derived = {"Installed-Size"} if (allowed | expected) & files.keys() else set()
        before, after = old[0].fields, new[0].fields
        for name in sorted(before.keys() | after.keys()):
            if name not in derived and before.get(name) != after.get(name):
                problems.append(f"field {name}: {before.get(name)!r} -> {after.get(name)!r}")
        members = _table_differences(old[0].members, new[0].members)
        problems += [f"control file {name}: {difference}" for name, difference in members.items()]
    return problems


def compare(old: list[Path], new: list[Path], allow: frozenset[str] = frozenset(),
            added: frozenset[str] = frozenset()) -> list[str]:
    """One line for each difference between the old and the new packages, apart from the content of the files in `allow`
    and the paths in `added`, which only the new packages have.

    One package on each side is compared whole; with more, the files, conffiles and triggers of a side count together.
    Raises ValueError for a package that cannot be read, for an allowed path that no package has, and for an added one
    that is not new."""
    return compare_packages([read(deb) for deb in old], [read(deb) for deb in new], allow, added)


def describe(package: Package) -> str:
    """The fields and the control files of a package, which do not count when packages are taken together."""
    lines = [f"--- {package.path.name}", *(f"{name}: {value}" for name, value in package.fields.items())]
    lines += [f"control file {name}: sha256 {entry['content']}" for name, entry in sorted(package.members.items())]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Are two builds of a package the same?")
    parser.add_argument("old", type=Path, metavar="OLD.deb")
    parser.add_argument("new", type=Path, nargs="+", metavar="NEW.deb")
    parser.add_argument("--union", action="store_true", help="the new packages together against the old one")
    parser.add_argument("--allow", action="append", default=[], metavar="PATH", help="a file whose content may differ")
    parser.add_argument("--added", action="append", default=[], metavar="PATH", help="a path only the new side has")
    args = parser.parse_args(argv)
    if args.union != (len(args.new) > 1):
        parser.error("--union takes two new packages or more, without it there is one")
    try:
        old, new = [read(args.old)], [read(deb) for deb in args.new]
        problems = compare_packages(old, new, frozenset(args.allow), frozenset(args.added))
    except (ValueError, OSError) as error:
        print(f"same_deb: {error}", file=sys.stderr)
        return 2
    if args.union:
        print("For the reader, these do not count:")
        print("\n".join(describe(package) for package in [*old, *new]))
    for problem in problems:
        print(problem)
    print(f"different in {len(problems)} places" if len(problems) > 1 else "different" if problems else "the same")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
