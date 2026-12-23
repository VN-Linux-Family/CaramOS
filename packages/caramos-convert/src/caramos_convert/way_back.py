"""The way back to Linux Mint, in words (design 4.6; TC-CONV-16).

The text is data/cach-quay-lai.txt, in Vietnamese and then in English, each written for its own reader. `finish` (Task
4b) writes it to /var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt and hands it to the window, which can save a copy
into the person's home; the page on the site carries the same text.

Way (3) has one `sudo mv` line for each of the person's own files that the conversion set aside: their sources and keys
for Lotus at CaramOS's paths, or another entry for Lotus. Never CaramOS's PPA, which would bring CaramOS's packages
back, and never Mint's old package list: a computer that came from 22.0 to 22.2 has 22.3's packages, and with the old
list it would get no more updates while apt reports no error. Who passes which files decides that; this module only
writes what it is given.

The template has two kinds of marks, each on a line of its own: `@IF_OWN@` and `@END_OWN@` around the step with the
moves, which is left out when there is nothing to move, and `@MOVES@`, where the lines go.
"""

from __future__ import annotations

import shlex
from pathlib import Path

NAME = "cach-quay-lai.txt"
# Installed by debian/install; in a checkout the file is in data/ beside src/.
_HERE = Path(__file__).resolve().parent
TEMPLATE = (_HERE.parents[1] / "data" / NAME if _HERE.parent.name == "src"
            else Path("/usr/share/caramos-convert") / NAME)
# Where the English text begins.
ENGLISH_HEADING = "GOING BACK TO LINUX MINT"
IF_OWN, END_OWN, MOVES = "@IF_OWN@", "@END_OWN@", "@MOVES@"
INDENT = "    "


def text(own: list[tuple[str, str]]) -> str:
    """The text about the way back, with a `sudo mv <from> <to>` line for each (where it lies now, where it was)."""
    moves = [f"{INDENT}sudo mv {shlex.quote(source)} {shlex.quote(target)}" for source, target in own]
    lines: list[str] = []
    keep = True
    for line in TEMPLATE.read_text(encoding="utf-8").splitlines():
        if line == IF_OWN:
            keep = bool(moves)
        elif line == END_OWN:
            keep = True
        elif keep:
            lines.extend(moves if line == MOVES else [line])
    return "\n".join(lines).rstrip("\n") + "\n"
