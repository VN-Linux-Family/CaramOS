"""The way back to Linux Mint, in words (design 4.6; TC-CONV-16).

The text is data/cach-quay-lai.txt, in Vietnamese and then in English, each written for its own reader. `finish` (Task
4b) writes it to /var/lib/caramos/before-caramos/CACH-QUAY-LAI.txt and hands it to the window, which can save a copy
into the person's home; the page on the site carries the same text.

Way (3) has one `sudo mv` line for each of the person's own files that the conversion set aside: their sources and keys
for Lotus at CaramOS's paths, or another entry for Lotus. Never CaramOS's PPA, which would bring CaramOS's packages
back, and never Mint's old package list: a computer that came from 22.0 to 22.2 has 22.3's packages, and with the old
list it would get no more updates while apt reports no error. Who passes which files decides that; this module only
writes what it is given.

It also names the apps that could not be installed, with the command for them: no page has shown them to somebody whose
conversion was finished by a start of the computer.

The template has two kinds of marks, each on a line of its own: `@IF_OWN@` and `@END_OWN@` around the step with the
moves, which is left out when there is nothing to move, and `@MOVES@`, where the lines go; in the same way `@IF_APPS@`,
`@END_APPS@` and `@INSTALL@` for the apps, and `@IF_22@` and `@IF_27@` for what only one of the two is told. `@APPS@` stands inside a sentence, for their names.
"""

from __future__ import annotations

import shlex
from collections.abc import Sequence
from pathlib import Path

from . import series, texts

NAME = "cach-quay-lai.txt"
# Installed by debian/install; in a checkout the file is in data/ beside src/.
_HERE = Path(__file__).resolve().parent
TEMPLATE = (_HERE.parents[1] / "data" / NAME if _HERE.parent.name == "src"
            else Path("/usr/share/caramos-convert") / NAME)
# Where the English text begins.
ENGLISH_HEADING = "GOING BACK TO LINUX MINT"
IF_OWN, END_OWN, MOVES = "@IF_OWN@", "@END_OWN@", "@MOVES@"
IF_APPS, END_APPS, INSTALL, APPS = "@IF_APPS@", "@END_APPS@", "@INSTALL@", "@APPS@"
# What is said to a computer that was a Mint 22, and to one that was a Mint 27.
IF_22, END_22, IF_27, END_27 = "@IF_22@", "@END_22@", "@IF_27@", "@END_27@"
INDENT = "    "


def text(own: list[tuple[str, str]], left_out: Sequence[str] = (), release: str = "") -> str:
    """The text about the way back, with a `sudo mv <from> <to>` line for each (where it lies now, where it was). It names
    the apps of `left_out`, which could not be installed. `release`: of the Linux Mint that this was."""
    moves = [f"{INDENT}sudo mv {shlex.quote(source)} {shlex.quote(target)}" for source, target in own]
    places = {MOVES: moves, INSTALL: [INDENT + texts.left_out("vi", {"left_out": left_out})[1]]}
    blocks = {IF_OWN: bool(moves), IF_APPS: bool(left_out), IF_27: series.of(release) is series.RESOLUTE}
    blocks[IF_22] = not blocks[IF_27]
    lines: list[str] = []
    lang, keep = "vi", True
    for line in TEMPLATE.read_text(encoding="utf-8").splitlines():
        if line == ENGLISH_HEADING:
            lang = "en"
        if line in blocks:
            keep = blocks[line]
        elif line in (END_OWN, END_APPS, END_22, END_27):
            keep = True
        elif keep:
            lines.extend(places.get(line, [line.replace(APPS, texts.joined(lang, left_out))]))
    return "\n".join(lines).rstrip("\n") + "\n"
