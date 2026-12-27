#!/usr/bin/env python3
"""What Mint's own upgrade tool knows of the way to Linux Mint 27, as a table of ours: data/mint-27.json.

    python3 -I tools/mint_data.py write [--deb FILE]    make the table anew
    python3 -I tools/mint_data.py check [--deb FILE]    compare it with the mintupgrade that Mint offers

Without --deb the package comes from Mint's repository, from a signed index (tools/qa/mint_archive.py). `check` exits
with 0 when nothing differs, 1 when something does (each difference on a line), 2 when the package could not be had or
read: then nobody knows, and nothing was compared.

The .deb is data. One file of it is read in memory and parsed with `ast`: only plain assignments of strings and lists of
strings count, and nothing of it is imported or run. A list that this program does not know is an error, because it is a
step of Mint's that caramos-upgrade would leave out in silence. A change of one of the files that hold the steps
themselves is a difference: a person reads what changed, and then writes the table anew.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_DIR.parents[1] / "tools/qa"))

import mint_archive  # noqa: E402 (-I leaves its folder out of the path)

TABLE = PACKAGE_DIR / "data/mint-27.json"
MIRROR = "http://packages.linuxmint.com"
DIST, NAME = "adrien", "mintupgrade"
USER_AGENT = "caramos-mint-data"
FOLDER = "./usr/lib/linuxmint/mintupgrade"
CONSTANTS = f"{FOLDER}/constants_mint.py"
# The steps, the options that apt gets and what runs at the end.
STEPS = ("checks.py", "apt_utils.py", "mintupgrade.py", "mint.postinstall")
# A text file of Mint's has a few kilobytes, and the whole package less than one megabyte.
MOST, MOST_UNPACKED = 4 * 1024 * 1024, 64 * 1024 * 1024
# A name with - or + at its end is good for dpkg, and an order for apt: take it away, put it in.
PACKAGE = re.compile(r"[a-z0-9][a-z0-9+.-]*[a-z0-9.]")

# Mint's lists that nothing here acts on. That is right as long as they are empty.
UNUSED = ("PACKAGES_PRE_REMOVALS", "NEW_ORPHANS_TO_KEEP")
TEXTS = {"ORIGIN_CODENAME": ("from", "mint"), "ORIGIN_BASE_CODENAME": ("from", "ubuntu"),
         "DESTINATION_CODENAME": ("to", "mint"), "DESTINATION_BASE_CODENAME": ("to", "ubuntu"),
         "KEYRING_MINT": ("keyrings", "mint"), "KEYRING_BASE": ("keyrings", "ubuntu"),
         "KEYRING_DBGSYM": ("keyrings", "dbgsym")}
LISTS = {"IMPORTANT_PACKAGES": ("important",), "KERNEL_META": ("kernel",), "PACKAGES_PRE_REMOVALS": ("pre_removals",),
         "NEW_ORPHANS_TO_KEEP": ("orphans_to_keep",), "CHECK_ABSENT": ("must_be_absent",),
         "CHECK_PRESENT": ("must_be_present",),
         "PACKAGES_ADDITIONS": ("additions", "all"), "PACKAGES_ADDITIONS_CINNAMON": ("additions", "cinnamon"),
         "PACKAGES_ADDITIONS_XFCE": ("additions", "xfce"),
         "PACKAGES_REMOVALS": ("removals", "all"), "PACKAGES_REMOVALS_CINNAMON": ("removals", "cinnamon"),
         "PACKAGES_REMOVALS_XFCE": ("removals", "xfce")}
# Names of the releases for people, packages that Mint's tool itself needs, and an edition that CaramOS does not have.
LEFT_OUT = ("ORIGIN", "DESTINATION", "SUPPORTED_EDITIONS", "CHECK_UP_TO_DATE", "PACKAGES_ADDITIONS_MATE",
            "PACKAGES_REMOVALS_MATE")


class DataError(Exception):
    """Mint's file is not what this program can read."""


def constants(text: str) -> dict:
    """The part of the table that constants_mint.py says. DataError when a list is missing, new, or no plain list."""
    try:
        body = ast.parse(text).body
    except (SyntaxError, ValueError, MemoryError, RecursionError) as error:
        raise DataError(f"constants_mint.py: {error or type(error).__name__}") from None
    values: dict[str, object] = {}
    for item in body:
        if isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant):
            continue
        if not (isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name)):
            raise DataError(f"constants_mint.py, line {item.lineno}: not a plain assignment")
        name = item.targets[0].id
        if name in values:
            raise DataError(f"constants_mint.py, line {item.lineno}: {name} is there twice")
        try:
            values[name] = ast.literal_eval(item.value)
        except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
            raise DataError(f"constants_mint.py, line {item.lineno}: {name} is computed") from None
    known = {*TEXTS, *LISTS}
    if unknown := sorted(set(values) - known - set(LEFT_OUT)):
        raise DataError(f"constants_mint.py has something new: {', '.join(unknown)}")
    if missing := sorted(known - set(values)):
        raise DataError(f"constants_mint.py does not have {', '.join(missing)}")
    if used := [name for name in UNUSED if values[name]]:
        raise DataError(f"constants_mint.py: {', '.join(used)} is not empty any more, and caramos-upgrade does not act on it yet")
    table: dict = {}
    for name, place in (TEXTS | LISTS).items():
        value = values[name]
        if name in TEXTS:
            good = isinstance(value, str) and bool(value)
        else:
            good = isinstance(value, list) and all(isinstance(one, str) and PACKAGE.fullmatch(one) for one in value)
        if not good:
            raise DataError(f"constants_mint.py: {name} is not {'a text' if name in TEXTS else 'a list of packages'}")
        *folders, last = place
        where = table
        for folder in folders:
            where = where.setdefault(folder, {})
        where[last] = value if name in TEXTS else sorted(value)
    return table


def read(deb: bytes) -> dict:
    """The whole table, from the bytes of a mintupgrade .deb."""
    with _dpkg_deb(deb, "--field") as control:
        fields = dict(line.split(": ", 1) for line in control.read(MOST).decode("utf-8", "replace").splitlines()
                      if re.match(r"[\w-]+: ", line))
    if fields.get("Package") != NAME:
        raise DataError(f"this is the package {fields.get('Package')}, not {NAME}")
    found: dict[str, bytes] = {}
    wanted = (CONSTANTS, *(f"{FOLDER}/{name}" for name in STEPS))
    try:
        # As a stream: what a small package unpacks to never lies in the memory as a whole.
        with _dpkg_deb(deb, "--fsys-tarfile") as stream, tarfile.open(fileobj=stream, mode="r|") as members:
            for member in members:
                if member.name in wanted and member.isfile() and member.size <= MOST:
                    found[member.name] = members.extractfile(member).read()
    except tarfile.TarError as error:
        raise DataError(f"{NAME}: {error}") from None
    for name in wanted:
        if name not in found:
            raise DataError(f"{NAME} {fields.get('Version')} has no {name.removeprefix('.')}")
    source = {"package": NAME, "version": fields.get("Version", ""), "sha256": hashlib.sha256(deb).hexdigest(),
              "steps": {name: hashlib.sha256(found[f"{FOLDER}/{name}"]).hexdigest() for name in STEPS}}
    return {"source": source, **constants(found[CONSTANTS].decode("utf-8", "replace"))}


class _Limited:
    """A stream that ends in a DataError when more comes out of it than any mintupgrade has."""

    def __init__(self, stream) -> None:
        self.stream, self.left = stream, MOST_UNPACKED

    def read(self, size: int) -> bytes:
        data = self.stream.read(size)
        self.left -= len(data)
        if self.left < 0:
            raise DataError(f"{NAME}: more than {MOST_UNPACKED} bytes unpacked")
        return data


@contextlib.contextmanager
def _dpkg_deb(deb: bytes, action: str) -> Iterator[_Limited]:
    """What dpkg-deb says of the package, which it gets as a file without a name."""
    with tempfile.TemporaryFile() as package, tempfile.TemporaryFile() as errors:
        package.write(deb)
        package.seek(0)
        with subprocess.Popen(["dpkg-deb", action, "/dev/stdin"], stdin=package, stdout=subprocess.PIPE, stderr=errors) as program:
            try:
                yield _Limited(program.stdout)
                # What a tar has left over is its padding.
                code = 0 if program.stdout.read(1) else program.wait()
            finally:
                program.kill()
        errors.seek(0)
        if code:
            raise DataError(errors.read().decode("utf-8", "replace").strip() or f"dpkg-deb: {code}")


def offered() -> bytes:
    """The mintupgrade that Mint offers for its new release today."""
    def fetch(url: str) -> bytes:
        return mint_archive.fetch(url, USER_AGENT)

    index = mint_archive.dist(MIRROR, DIST, fetch)
    found = [one for text in index.packages.values() for one in mint_archive.stanzas(text) if one.get("Package") == NAME]
    if len(found) != 1:
        raise DataError(f"{len(found)} packages {NAME} in {DIST}, not one")
    deb = fetch(f"{MIRROR}/{found[0]['Filename']}")
    if hashlib.sha256(deb).hexdigest() != found[0].get("SHA256"):
        raise DataError(f"{found[0]['Filename']} is not the one in the index")
    return deb


def differences(ours: dict, theirs: dict) -> list[str]:
    """What is not the same, a line each. A new version alone is none: most of them bring only translations."""
    lines = []
    for name, digest in theirs["source"]["steps"].items():
        if ours["source"].get("steps", {}).get(name) != digest:
            lines.append(f"{name}, Mint's steps: changed since {ours['source'].get('version')}. Read what is new in it")
    old, new = _flat(ours), _flat(theirs)
    for key in sorted({*old, *new}):
        before, now = old.get(key), new.get(key)
        if before == now:
            continue
        if isinstance(before, list) and isinstance(now, list):
            lines += [f"{key}: + {name}" for name in sorted(set(now) - set(before))]
            lines += [f"{key}: - {name}" for name in sorted(set(before) - set(now))]
        else:
            lines.append(f"{key}: {before} -> {now}")
    return lines


def _flat(table: dict, above: str = "") -> dict[str, object]:
    found: dict[str, object] = {}
    for key, value in table.items():
        if isinstance(value, dict):
            found |= _flat(value, f"{above}{key}.") if above or key != "source" else {}
        else:
            found[f"{above}{key}"] = value
    return found


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Mint's data for the upgrade to Linux Mint 27.")
    parser.add_argument("action", choices=("write", "check"))
    parser.add_argument("--deb", type=Path, help="a mintupgrade .deb that is here already, instead of Mint's repository")
    parser.add_argument("--table", type=Path, default=TABLE)
    args = parser.parse_args(argv)
    try:
        theirs = read(args.deb.read_bytes() if args.deb else offered())
        ours = json.loads(args.table.read_text(encoding="utf-8")) if args.action == "check" else {}
    except (DataError, mint_archive.ReleaseError, ValueError, *mint_archive.BROKEN_DOWNLOAD) as error:
        print(f"mint_data: {error}", file=sys.stderr)
        return 2
    version = theirs["source"]["version"]
    if args.action == "write":
        args.table.write_text(json.dumps(theirs, indent=1) + "\n", encoding="utf-8")
        print(f"{args.table.name}: from {NAME} {version}")
        return 0
    lines = differences(ours, theirs)
    print("\n".join(lines) or f"{args.table.name} says what {NAME} {version} says")
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
