#!/usr/bin/env python3
"""A local apt repository of the .deb files just built (design 4.8; tools/build/README.md).

CI and piuparts install the stamped caramos-ota and caramos-desktop from here, never from a PPA. The repository is
flat (`deb [trusted=yes] file:/path ./`): the .deb files, `Packages` from `dpkg-scanpackages --multiversion`, and a
`Release` with `Origin: CaramOS-local`, which the pin of `pin_text()` raises above every other source, so the stamped
caramos-ota (1.7.0~test0) wins over any newer caramos-ota on a PPA.

  local_repo.py write OUT DEB...   copy the .deb files into OUT (new or empty) and index them; prints OUT
  local_repo.py sources PATH       the sources.list line of the repository at PATH
  local_repo.py pin                the apt preferences that pin it

Python 3.12, standard library only; `write` needs dpkg-scanpackages (dpkg-dev). Exit 0, 2 on a bad argument.
"""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ORIGIN = "CaramOS-local"


def write_repo(out: Path, debs: list[Path]) -> Path:
    """Copy `debs` into `out` (created if missing, must hold nothing else), write Packages and Release; return out.

    A failure takes back what was written, and `out` too when it was missing: .deb files without an index are no
    repository. Only its own files: `out` may be a folder that somebody else uses by now."""
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"{out} is not empty")
    if not debs:
        raise ValueError("no .deb files")
    existed = out.exists()
    out.mkdir(parents=True, exist_ok=True)
    try:
        _fill_repo(out, debs)
    except BaseException:
        for name in (*(deb.name for deb in debs), "Packages", "Release"):
            (out / name).unlink(missing_ok=True)
        if not existed:
            out.rmdir()
        raise
    return out


def _fill_repo(out: Path, debs: list[Path]) -> None:
    for deb in debs:
        if deb.suffix != ".deb" or not deb.is_file():
            raise ValueError(f"not a .deb file: {deb}")
        shutil.copy2(deb, out / deb.name)
    scan = subprocess.run(
        ["dpkg-scanpackages", "--multiversion", "."], cwd=out, check=True, capture_output=True
    )
    (out / "Packages").write_bytes(scan.stdout)
    packages = scan.stdout
    (out / "Release").write_text(
        f"Origin: {ORIGIN}\n"
        f"Label: {ORIGIN}\n"
        "Suite: local\n"
        # apt warns "Invalid 'Date' entry" on a Release without one.
        f"Date: {email.utils.formatdate(usegmt=True)}\n"
        "SHA256:\n"
        f" {hashlib.sha256(packages).hexdigest()} {len(packages)} Packages\n",
        encoding="utf-8",
    )


def sources_line(path: Path) -> str:
    return f"deb [trusted=yes] file:{path} ./"


def pin_text() -> str:
    return f"Package: *\nPin: release o={ORIGIN}\nPin-Priority: 1001\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    write = commands.add_parser("write", help="copy the .deb files into OUT and index them")
    write.add_argument("out", type=Path)
    write.add_argument("debs", type=Path, nargs="+")
    sources = commands.add_parser("sources", help="print the sources.list line of the repository at PATH")
    sources.add_argument("path", type=Path)
    commands.add_parser("pin", help="print the apt preferences that pin the repository")
    args = parser.parse_args(argv)

    if args.command == "write":
        try:
            print(write_repo(args.out.resolve(), [deb.resolve() for deb in args.debs]))
        except ValueError as error:
            print(f"local_repo.py: {error}", file=sys.stderr)
            return 2
    elif args.command == "sources":
        print(sources_line(args.path.resolve()))
    else:
        sys.stdout.write(pin_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
