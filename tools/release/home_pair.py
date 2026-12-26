"""The two ISOs of a release that were built on our own machine, as the release's tag names them.

A tag of a series whose ISOs GitHub does not build (iso_on_github in caramos_ota/series.py) has them in its message:

    CaramOS 2.0.0

    ISOs built on our own machine:
    <SHA-256>  CaramOS-2.0.0-cinnamon-amd64.iso
    <SHA-256>  CaramOS-2.0.0-xfce-amd64.iso

make tag-release writes it after home_iso.py has looked into both. upload.py (check 4), the workflow (iso_gate.py) and
`home_iso.py r2` read it, so nothing but these two files can go out under that tag. Standard library only.
"""

from __future__ import annotations

import re

EDITIONS = ("cinnamon", "xfce")
TITLE = "ISOs built on our own machine:"
LINE = re.compile(r"([0-9a-f]{64})  (\S+)")


class Unreadable(Exception):
    """A message that names ISOs, but not exactly the two of this release."""


def iso_name(version: str, edition: str) -> str:
    return f"CaramOS-{version}-{edition}-amd64.iso"


def lines(version: str, sums: dict[str, str]) -> str:
    """What the tag's message gets; `sums`: edition -> SHA-256."""

    return "\n".join([TITLE, *(f"{sums[edition]}  {iso_name(version, edition)}" for edition in EDITIONS)])


def read(message: str, version: str) -> dict[str, str] | None:
    """edition -> SHA-256 of the pair that this message names; None when it names none."""

    text = [line.rstrip() for line in message.splitlines()]
    if TITLE not in text:
        if ".iso" in message:
            raise Unreadable(f"the tag's message names an ISO without the line {TITLE!r}")
        return None
    named = [LINE.fullmatch(line) for line in text[text.index(TITLE) + 1:] if line]
    sums = {match[2]: match[1] for match in named if match}
    if len(named) != len(EDITIONS) or set(sums) != {iso_name(version, edition) for edition in EDITIONS}:
        raise Unreadable(f"after {TITLE!r} the tag's message must have two lines and no more: the SHA-256 and the name of "
                         f"{' and of '.join(iso_name(version, edition) for edition in EDITIONS)}")
    return {edition: sums[iso_name(version, edition)] for edition in EDITIONS}
