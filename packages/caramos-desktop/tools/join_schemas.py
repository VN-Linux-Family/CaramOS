#!/usr/bin/env python3
"""Join the fragments of the gschema override that caramos-settings-common ships:

    python3 -I tools/join_schemas.py FOLDER OUT

FOLDER (gschema/) holds one fragment per area, <NN>-<name>.override, so that two people never edit the same file. OUT
gets them in the byte order of their names, each after a comment line with its name. debian/build.d/30-defaults runs it.
When FOLDER is the gschema/ of a package folder, the gschema/ of the series being built (series/<codename>/gschema/,
tools/series.py) adds its fragments, and one of the same name takes the place of the one for every series.

glib is quiet about a wrong override on people's computers: it leaves out the whole file for one line that it cannot
read, and of a key that is set twice it takes the last one. So both are mistakes here: exit status 2, every mistake on
stderr as `<file>:<line>: <reason>`, and no OUT. Whether glib knows the schemas and keys, and what they are then, is
checked by tests/test_defaults.py.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import series  # noqa: E402

NAME = "<NN>-<name>.override"
NAME_RE = re.compile(r"[0-9]{2}-[a-z0-9-]+\.override")
# [schema:DESKTOP] counts only in sessions whose $XDG_CURRENT_DESKTOP names DESKTOP, and wins over [schema] there.
GROUP_RE = re.compile(r"\[[A-Za-z0-9._-]+(?::[A-Za-z0-9._-]+)?\]")
# What glib takes as blank. Python's strip() and \s also take a no-break space, a vertical tab and others: a line with
# only one of these makes glib leave out the whole file.
BLANK = " \t\r\f"
VALUE_RE = re.compile(rf"(?P<key>[A-Za-z0-9_-]+)[{BLANK}]*=[{BLANK}]*\S.*")


def fragments(folder: Path) -> list[Path]:
    """The files to join, in the byte order of their names: those of FOLDER, and of the series' own gschema/ when FOLDER
    is the gschema/ of a package folder."""
    package_dir = folder.parent
    found = {path.name: path for path in folder.iterdir()}
    if folder.name == "gschema" and (package_dir / "debian/changelog").is_file():
        found = series.entries(package_dir, "gschema")
    return [found[name] for name in sorted(found)]


def join(folder: Path) -> tuple[str, list[str]]:
    """The joined text, and the mistakes."""
    parts: list[str] = []
    mistakes: list[str] = []
    places: dict[tuple[str, str], str] = {}  # (group, key) -> where it was set first
    for path in fragments(folder):
        if NAME_RE.fullmatch(path.name) is None:
            mistakes.append(f"{path}:1: name the fragment {NAME}")
            continue
        parts.append(f"# {folder.name}/{path.name}\n")
        group = ""
        for number, content in enumerate(path.read_bytes().rstrip(b"\n").split(b"\n"), start=1):
            place = f"{path}:{number}"
            try:
                line = content.decode("utf-8")
            except UnicodeDecodeError:
                mistakes.append(f"{place}: not UTF-8, and glib leaves out the whole file")
                continue
            parts.append(f"{line}\n")
            if not line.strip(BLANK) or line.startswith("#"):
                continue
            if GROUP_RE.fullmatch(line):
                group = line
            elif (match := VALUE_RE.fullmatch(line)) is None:
                mistakes.append(
                    f"{place}: {line!r} is neither [schema], [schema:DESKTOP], key=value, a comment (#) nor empty"
                )
            elif not group:
                mistakes.append(f"{place}: {match['key']} belongs to no schema: write [schema] above it")
            elif (first := places.setdefault((group, match["key"]), place)) != place:
                mistakes.append(f"{place}: {match['key']} of {group} is set in {first} already")
        parts.append("\n")
    if not parts and not mistakes:
        mistakes.append(f"{folder}:1: no fragment {NAME}")
    return "".join(parts).rstrip("\n") + "\n", mistakes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("folder", type=Path, metavar="FOLDER")
    parser.add_argument("out", type=Path, metavar="OUT")
    arguments = parser.parse_args()
    text, mistakes = join(arguments.folder)
    if mistakes:
        print("\n".join(mistakes), file=sys.stderr)
        return 2
    arguments.out.parent.mkdir(parents=True, exist_ok=True)
    arguments.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
