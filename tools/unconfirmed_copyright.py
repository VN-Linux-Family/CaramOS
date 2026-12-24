#!/usr/bin/env python3
"""Stop a release while the source of a picture is neither confirmed nor accepted as unknown (TC-PKG-14).

  tools/unconfirmed_copyright.py [FILE...]

Reads DEP-5 copyright files and prints one line `<copyright file>: <path>: source not confirmed` for every path that a
`Files:` stanza names when its licence is `unconfirmed`, or its holder is or is another word for "nobody knows"
(UNKNOWN_HOLDER_RE), also when one field names several paths.

tools/unconfirmed_accepted.tsv lists the pictures that the owner of the project releases without a source until they are
replaced, one `<copyright file><TAB><path>` per line, exact names only. They are printed first, as
`<copyright file>: <path>: source not confirmed, accepted until it is replaced`, and do not stop a release; every other
path does. A line whose path is not reported any more (the picture was replaced, renamed or got a source) is an error
that names the line to delete, so that no line waits for a later picture of that name; with FILE arguments, which are
only a part of the files, that is not checked.

It fails closed: a stanza passes only when every licence name in it is one of KNOWN_LICENCES, the free licences the
repository's copyright files use. A name that is not in the list (a typo of `unconfirmed`, `unknown`, `GPL-3+/x`, a
word with an invisible character in it), a field that DEP-5 does not have in that kind of paragraph (`Licence:`,
`File:`), a paragraph that is neither the header, a `Files:` stanza nor a stand-alone licence, a byte order mark or
another invisible formatting character, are all errors. A new free licence is added to KNOWN_LICENCES by hand, once
somebody has read it.

Without FILE it reads, from the top of the repository, every packages/<name>/debian/copyright and
packages/<name>/<version>/debian/copyright (a package folder with a debian/ folder and no copyright file is an
error, so a new package cannot be forgotten), the stanza files of every debian/copyright.d/ there,
assets/grub/copyright (the USB boot menu) and config/copyright (the installer's slides). Not the submodules
(OTHER_REPOSITORIES): the App Center has a repository and releases of its own, and the answer may not depend on
whether somebody has checked it out, as the ISO build of a tag does.

Exit status: 0 when no path is reported, or only accepted ones; 1 when another one is; 2 when a file or the list is
missing or cannot be read, when the list is malformed or has a line that is not needed any more, when a copyright.d has
no stanza file, or when a file is not DEP-5 text this tool can vouch for (see above; also a line that is no field, a
field twice in one paragraph, a `Files:` stanza without paths, holder or licence name). It never takes "I could not read
it" for "nothing to report". Errors win over reports.

Where it runs (docs/release-process.md, 1.7.x): first in `make -C packages/caramos-ota check-release` (step 3, and in
`make release` and `make docker-release`), in build.yml before the ISO of a tag is built (step 8), in
`make -C packages/caramos-desktop source` unless the version has ~test, and in `make -C packages/caramos-ota source`
unless the version has a ~ (step 9). Test builds do not run it. `make -i` ignores its exit status, as it ignores every
failing command: that is a person's explicit override, not a way through by mistake.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

TOP = Path(__file__).resolve().parents[1]
ACCEPTED = "tools/unconfirmed_accepted.tsv"
OTHER_REPOSITORIES = ("caramos-app-center",)
# The names tools/maintscripts.py appends to the packages' copyright files (debian/copyright.d/README).
STANZA_FILE_RE = re.compile(r"[0-9]{2}-[a-z0-9-]+")
FIELD_RE = re.compile(r"(?P<name>[A-Za-z][A-Za-z0-9-]*):(?P<value>.*)")
UNCONFIRMED = "unconfirmed"
# The free licences of the repository's copyright files, in lower case (DEP-5 short names are matched without
# regard to case). Each one allows sharing what it covers. Bitstream-Vera (DejaVu, assets/grub) lets anybody copy,
# change and pass on the fonts, also sold as part of a larger work; changed fonts may not be called Bitstream or Vera.
KNOWN_LICENCES = frozenset(name.lower() for name in (
    "Apache-2.0", "Bitstream-Vera", "BSD-2-clause", "BSD-3-clause", "CC-BY-SA-3.0", "CC-BY-SA-4.0", "CC0-1.0",
    "CDDL-1.0", "Expat",
    "GPL-2", "GPL-2+", "GPL-2.0+", "GPL-2+~with-OpenSSL-Exception", "GPL-3", "GPL-3+", "LGPL-2.0+", "LGPL-2.1+",
    "LGPL-3", "MIT", "MIT-CMU", "OFL-1.1", "pnmcolormap", "public-certificates", "public-domain", "PublicDomain", "Unicode-ICU",
))
OPERATORS = ("and", "or")
# A holder cannot be checked against a list as a licence can: these are the words of a careless text, `unconfirmed`
# anywhere and the others where the name should be, after the years. A note behind a name says less: "Gr3q (not
# confirmed whether that is ...)" names a holder.
UNKNOWN_HOLDER_RE = re.compile(r"unconfirm|^[\d\s,-]*(?:(?:not confirmed|unknown|todo|tbd|fixme|nobody)\b|\?)",
                               re.IGNORECASE)
ACCEPTED_NAME_RE = re.compile(r"[^\s*?]+")
LICENCE_WORD_RE = re.compile(r"[^\s(),]+")
# The fields of each kind of paragraph (copyright-format 1.0).
HEADER_FIELDS = {"format", "upstream-name", "upstream-contact", "source", "disclaimer", "comment", "license",
                 "copyright", "files-excluded"}
FILES_FIELDS = {"files", "copyright", "license", "comment"}
LICENCE_FIELDS = {"license", "comment"}


class CopyrightError(Exception):
    """A file this tool cannot vouch for."""


def package_folders(top: Path) -> list[Path]:
    """The debian/ folders of the repository's packages: packages/<name>/debian and packages/<name>/<v>/debian."""
    return sorted(path for pattern in ("packages/*/debian", "packages/*/*/debian") for path in top.glob(pattern)
                  if path.is_dir() and path.relative_to(top).parts[1] not in OTHER_REPOSITORIES)


def default_files() -> list[tuple[Path, str]]:
    """(path on disk, name printed) of the files that make up the copyright of what CaramOS releases."""
    names = []
    for debian in package_folders(TOP):
        folder = debian.relative_to(TOP).as_posix()
        names.append(f"{folder}/copyright")
        stanzas = debian / "copyright.d"
        if stanzas.exists():
            found = sorted(path.name for path in stanzas.iterdir() if STANZA_FILE_RE.fullmatch(path.name)) \
                if stanzas.is_dir() else []
            if not found:
                raise CopyrightError(f"{folder}/copyright.d: no stanza file <NN>-<area>")
            names += [f"{folder}/copyright.d/{name}" for name in found]
    if not names:
        raise CopyrightError("packages/: no package folder with a debian/ folder")
    names += ["assets/grub/copyright", "config/copyright"]
    return [(TOP / name, name) for name in names]


def paragraphs(text: str) -> list[list[tuple[int, str, list[str]]]]:
    """The paragraphs of a deb822 text: per field its line number, its name in lower case, and its lines (the first
    after the colon). Comment lines (a # in the first column) are dropped wherever they are, as deb822(5) says."""
    if text.startswith("\ufeff"):
        raise CopyrightError("a byte order mark before the first field")
    found: list[list[tuple[int, str, list[str]]]] = [[]]
    for number, line in enumerate(text.splitlines(), 1):
        hidden = [char for char in line if unicodedata.category(char) == "Cf"]
        if hidden:
            raise CopyrightError(f"line {number}: an invisible character U+{ord(hidden[0]):04X}")
        if line.startswith("#"):
            continue
        if not line.strip():
            if found[-1]:
                found.append([])
            continue
        if line[0] in " \t":
            if not found[-1]:
                raise CopyrightError(f"line {number}: a continuation line without a field")
            found[-1][-1][2].append(line.strip())
            continue
        match = FIELD_RE.fullmatch(line)
        if match is None:
            raise CopyrightError(f"line {number}: neither a field nor a continuation line: {line!r}")
        name = match["name"].lower()
        if any(field == name for _, field, _ in found[-1]):
            raise CopyrightError(f"line {number}: the field {match['name']} twice in one paragraph")
        found[-1].append((number, name, [match["value"].strip()]))
    return [paragraph for paragraph in found if paragraph]


def licence_names(expression: str, number: int) -> list[str]:
    """The licence names of a `License:` line, in lower case; an error for a name nobody has vetted."""
    words = LICENCE_WORD_RE.findall(expression.lower())
    names = [word for word in words if word not in OPERATORS]
    if not names:
        raise CopyrightError(f"line {number}: a License: field without a licence name")
    unknown = [word for word in names if word != UNCONFIRMED and word not in KNOWN_LICENCES]
    if unknown:
        raise CopyrightError(f"line {number}: the licence name {unknown[0]!r} is not one of the known free licences "
                             "(tools/unconfirmed_copyright.py, KNOWN_LICENCES)")
    return names


def says_unconfirmed(lines: list[str]) -> bool:
    return any(UNKNOWN_HOLDER_RE.search(line) for line in lines)


def unconfirmed(text: str) -> list[str]:
    """The paths of the `Files:` stanzas whose licence or holder is `unconfirmed`, in their order."""
    found = []
    parsed = paragraphs(text)
    if not parsed:
        raise CopyrightError("no paragraph at all")
    for index, paragraph in enumerate(parsed):
        fields = {name: (number, lines) for number, name, lines in paragraph}
        first = paragraph[0][0]
        if "format" in fields:
            kind, allowed = "the header", HEADER_FIELDS
            if index:
                raise CopyrightError(f"line {first}: a header (Format:) that is not the first paragraph")
        elif "files" in fields:
            kind, allowed = "a Files: stanza", FILES_FIELDS
        elif "license" in fields:
            kind, allowed = "a stand-alone licence", LICENCE_FIELDS
        else:
            raise CopyrightError(f"line {first}: a paragraph that is neither the header (Format:), a Files: stanza "
                                 "nor a stand-alone License: paragraph")
        for number, name, _ in paragraph:
            if name not in allowed:
                raise CopyrightError(f"line {number}: the field {name!r} does not belong in {kind}")
        if kind == "the header":
            if "license" in fields:
                number, lines = fields["license"]
                if UNCONFIRMED in licence_names(lines[0], number):
                    found.append("(the header's licence)")
            if "copyright" in fields and says_unconfirmed(fields["copyright"][1]):
                found.append("(the header's holder)")
            continue
        number, lines = fields["license"] if "license" in fields else (first, [""])
        if kind == "a stand-alone licence":
            names = licence_names(lines[0], number)
            if len(names) != 1:
                raise CopyrightError(f"line {number}: a stand-alone License: paragraph names one licence")
            if names == [UNCONFIRMED]:
                found.append(f"(the licence paragraph of line {number})")
            continue
        number, lines = fields["files"]
        paths = " ".join(lines).split()
        if not paths:
            raise CopyrightError(f"line {number}: a Files: field without paths")
        if "license" not in fields or not fields["license"][1][0]:
            raise CopyrightError(f"line {number}: the stanza of {paths[0]} has no License: name")
        if "copyright" not in fields or not " ".join(fields["copyright"][1]).strip():
            raise CopyrightError(f"line {number}: the stanza of {paths[0]} has no Copyright: holder")
        licence_number, licence_lines = fields["license"]
        if UNCONFIRMED in licence_names(licence_lines[0], licence_number) or says_unconfirmed(fields["copyright"][1]):
            found += paths
    return found


def accepted_pictures() -> dict[tuple[str, str], int]:
    """(copyright file, path) of each picture on the list ACCEPTED, with the number of its line."""
    try:
        text = (TOP / ACCEPTED).read_bytes().decode("utf-8")
    except FileNotFoundError:
        raise CopyrightError(f"{ACCEPTED}: missing") from None
    except (OSError, UnicodeDecodeError) as error:
        raise CopyrightError(f"{ACCEPTED}: {error}") from None
    found: dict[tuple[str, str], int] = {}
    # Not splitlines(): a carriage return belongs to the name before it, and is refused there.
    for number, line in enumerate(text.removesuffix("\n").split("\n"), 1):
        if line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 2 or not all(ACCEPTED_NAME_RE.fullmatch(field) for field in fields):
            raise CopyrightError(f"{ACCEPTED}: line {number}: not <copyright file><TAB><path>, two exact names without "
                                 f"spaces, * or ?: {line!r}")
        entry = (fields[0], fields[1])
        if entry in found:
            raise CopyrightError(f"{ACCEPTED}: line {number}: the same picture as line {found[entry]}")
        found[entry] = number
    return found


def name_in_repository(path: Path) -> str:
    """The name the list has for a FILE argument, "" for a file outside the repository."""
    path = path.resolve()
    return path.relative_to(TOP).as_posix() if path.is_relative_to(TOP) else ""


def main(argv: list[str]) -> int:
    errors: list[str] = []
    reports: list[str] = []
    taken: list[str] = []
    try:
        accepted = accepted_pictures()
        files = [(Path(name), name) for name in argv] if argv else default_files()
    except (CopyrightError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    needless = dict(accepted)
    for path, name in files:
        try:
            text = path.read_bytes().decode("utf-8")
            listed = name_in_repository(path) if argv else name
            for entry in unconfirmed(text):
                if (listed, entry) in accepted:
                    needless.pop((listed, entry), None)
                    taken.append(f"{name}: {entry}: source not confirmed, accepted until it is replaced")
                else:
                    reports.append(f"{name}: {entry}: source not confirmed")
        except FileNotFoundError:
            errors.append(f"{name}: missing")
        except UnicodeDecodeError as error:
            errors.append(f"{name}: not UTF-8 ({error.reason} at byte {error.start})")
        except (CopyrightError, OSError) as error:
            errors.append(f"{name}: {error}")
    # Only when every default file was read is a line without a report known to be needless.
    if not argv and not errors:
        errors += [f"{ACCEPTED}: line {number}: {name}: {entry} is not reported as unconfirmed any more: "
                   "delete this line" for (name, entry), number in needless.items()]
    for line in taken + reports:
        print(line)
    for line in errors:
        print(f"Error: {line}", file=sys.stderr)
    if errors:
        print("Error: the copyright of what CaramOS releases cannot be vouched for: no release until the errors above "
              "are fixed", file=sys.stderr)
        return 2
    if reports:
        print(f"Error: {len(reports)} pictures or files have no confirmed source: no release until the owner names "
              f"their source and licence in the files above, or accepts them by name in {ACCEPTED}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
