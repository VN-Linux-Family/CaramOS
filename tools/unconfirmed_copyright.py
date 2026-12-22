#!/usr/bin/env python3
"""Stop a release while the source of a picture is not confirmed (TC-PKG-14).

  tools/unconfirmed_copyright.py [FILE...]

Reads DEP-5 copyright files and prints, for every path that a `Files:` stanza with the licence `unconfirmed` names,
one line `<copyright file>: <path>: source not confirmed`, also when one field names several paths. Without FILE it
reads, from the top of the repository, packages/caramos-desktop/debian/copyright, the stanza files of
packages/caramos-desktop/debian/copyright.d/, assets/grub/copyright, and packages/caramos-artwork/debian/copyright
once that package's folder is there.

Exit status: 0 when no path is reported; 1 when one is; 2 when a file is missing or cannot be read, when copyright.d
has no stanza file, or when a file is no valid DEP-5 text: a line that is no field, a field twice in one stanza, a
`Files:` stanza without paths or without a licence name. It never takes "I could not read it" for "nothing to
report". Errors win over reports.

Where it runs (docs/release-process.md, 1.7.x): first in `make -C packages/caramos-ota check-release` (step 3, and in
`make release` and `make docker-release`), in build.yml before the ISO of a tag is built (step 8), in
`make -C packages/caramos-desktop source` unless the version has ~test (step 9). Test builds do not run it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

TOP = Path(__file__).resolve().parents[1]
DESKTOP = "packages/caramos-desktop/debian"
ARTWORK = "packages/caramos-artwork"
# The names tools/maintscripts.py appends to the packages' copyright files (debian/copyright.d/README).
STANZA_FILE_RE = re.compile(r"[0-9]{2}-[a-z0-9-]+")
FIELD_RE = re.compile(r"(?P<name>[^\s:#-][^\s:]*):(?P<value>.*)")
# The word in a licence expression: `GPL-3+ or unconfirmed`, `(MIT or unconfirmed), GPL-2+` all count.
UNCONFIRMED = "unconfirmed"
LICENCE_WORD_RE = re.compile(r"[^\s(),]+")


class CopyrightError(Exception):
    """A file this tool cannot vouch for."""


def default_files() -> list[tuple[Path, str]]:
    """(path on disk, name printed) of the files that make up the copyright of what CaramOS releases."""
    names = [f"{DESKTOP}/copyright"]
    stanzas = TOP / DESKTOP / "copyright.d"
    found = sorted(path.name for path in stanzas.iterdir() if STANZA_FILE_RE.fullmatch(path.name)) \
        if stanzas.is_dir() else []
    if not found:
        raise CopyrightError(f"{DESKTOP}/copyright.d: no stanza file <NN>-<area> (or no such folder)")
    names += [f"{DESKTOP}/copyright.d/{name}" for name in found]
    names.append("assets/grub/copyright")
    if (TOP / ARTWORK).exists():
        names.append(f"{ARTWORK}/debian/copyright")
    return [(TOP / name, name) for name in names]


def stanzas(text: str) -> list[list[tuple[int, str, list[str]]]]:
    """The paragraphs of a deb822 text: per field its line number, its name in lower case, and its lines (the first
    after the colon). Comment lines (a # in the first column) are dropped wherever they are, as deb822(5) says."""
    paragraphs: list[list[tuple[int, str, list[str]]]] = [[]]
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("#"):
            continue
        if not line.strip():
            if paragraphs[-1]:
                paragraphs.append([])
            continue
        if line[0] in " \t":
            if not paragraphs[-1]:
                raise CopyrightError(f"line {number}: a continuation line without a field")
            paragraphs[-1][-1][2].append(line.strip())
            continue
        match = FIELD_RE.fullmatch(line)
        if match is None:
            raise CopyrightError(f"line {number}: neither a field nor a continuation line: {line!r}")
        name = match["name"].lower()
        if any(field == name for _, field, _ in paragraphs[-1]):
            raise CopyrightError(f"line {number}: the field {match['name']} twice in one stanza")
        paragraphs[-1].append((number, name, [match["value"].strip()]))
    return [paragraph for paragraph in paragraphs if paragraph]


def unconfirmed(text: str) -> list[str]:
    """The paths of the `Files:` stanzas whose licence names `unconfirmed`, in their order."""
    found = []
    paragraphs = stanzas(text)
    if not paragraphs:
        raise CopyrightError("no stanza at all")
    for paragraph in paragraphs:
        fields = {name: (number, lines) for number, name, lines in paragraph}
        if "files" not in fields:
            continue
        number, lines = fields["files"]
        paths = " ".join(lines).split()
        if not paths:
            raise CopyrightError(f"line {number}: a Files: field without paths")
        if "license" not in fields or not fields["license"][1][0]:
            raise CopyrightError(f"line {number}: the stanza of {paths[0]} has no License: name")
        words = LICENCE_WORD_RE.findall(fields["license"][1][0].lower())
        if UNCONFIRMED in words:
            found += paths
    return found


def main(argv: list[str]) -> int:
    errors: list[str] = []
    reports: list[str] = []
    if argv:
        files = [(Path(name), name) for name in argv]
    else:
        try:
            files = default_files()
        except (CopyrightError, OSError) as error:
            print(f"Error: {error}", file=sys.stderr)
            return 2
    for path, name in files:
        try:
            text = path.read_bytes().decode("utf-8")
            reports += [f"{name}: {entry}: source not confirmed" for entry in unconfirmed(text)]
        except FileNotFoundError:
            errors.append(f"{name}: missing")
        except UnicodeDecodeError as error:
            errors.append(f"{name}: not UTF-8 ({error.reason} at byte {error.start})")
        except (CopyrightError, OSError) as error:
            errors.append(f"{name}: {error}")
    for line in reports:
        print(line)
    for line in errors:
        print(f"Error: {line}", file=sys.stderr)
    if errors:
        print("Error: the copyright of what CaramOS releases cannot be checked: no release", file=sys.stderr)
        return 2
    if reports:
        print(f"Error: {len(reports)} pictures or files have no confirmed source: no release until the owner names "
              "their source and licence in the files above", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
