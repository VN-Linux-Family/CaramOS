#!/usr/bin/env python3
"""Which old ISOs of an edition may leave Cloudflare R2, now that a new one is there.

    r2_keep.py cinnamon|xfce NEW_ISO --offered URL < names-on-r2      one a line, in and out; exit 0
                                                                      1: refused, 2: called wrongly

Kept are NEW_ISO, the two highest releases, the highest release of every major line (1.x, 2.x), and the ISO that the
site's download button leads to now: URL is where https://caramos.vietnamlinuxfamily.net/tai/<edition> sends people.
The button goes to a new release up to a day after its tag, and stays on an old one while a release is bad (1.6.x, with
1.7.0 and 1.7.0.1 on R2). Without its ISO on R2 the site sends people to SourceForge, a day for one ISO in Vietnam; and
an old ISO takes 18 hours to bring back. The last ISO of 1.x stays after 2.0.1 and 2.0.2: a computer that cannot go up
(NVIDIA 470, Broadcom, VirtualBox, a school lab) is installed from it again, and the way back from CaramOS 2 by a USB
stick needs it.

A trial ISO (CaramOS-2.0.0-test2-cinnamon-amd64.iso) is no release: it is never printed and never counts, also not as
the highest of its line. It leaves R2 by hand.

Only names like CaramOS-1.7.0-cinnamon-amd64.iso or CaramOS-1.7.0.1-cinnamon-amd64.iso, of this edition, are ever
printed. When it is not certain what the site offers, or when NEW_ISO or the offered one is not on R2, nothing is
printed. build.yml and r2-upload.yml delete what is printed (docs/caramos-1.7-packages/plan-phase-4a-release.md,
Task 13). Standard library only.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable

R2 = "https://download.caramos.vietnamlinuxfamily.net/"
EDITIONS = ("cinnamon", "xfce")
NUMBER = r"(?:0|[1-9][0-9]*)"
RELEASE_ISO = re.compile(rf"CaramOS-(?P<release>{NUMBER}(?:\.{NUMBER}){{2,3}})-(?P<edition>[a-z]+)-amd64\.iso")


class Refused(Exception):
    """Nothing may be deleted; the text says why."""


def release_of(name: str, edition: str) -> tuple[int, ...] | None:
    """The release of an ISO of EDITION, (1, 7, 0) or (1, 7, 0, 1); None for every other name."""
    match = RELEASE_ISO.fullmatch(name)
    if not match or match["edition"] != edition:
        return None
    return tuple(int(number) for number in match["release"].split("."))


def not_needed(edition: str, new_iso: str, offered_url: str, on_r2: Iterable[str]) -> list[str]:
    """The names of ON_R2 that may be deleted, the oldest first."""
    offered = offered_url.removeprefix(R2)
    if offered == offered_url or release_of(offered, edition) is None:
        raise Refused(f"the site offers {offered_url!r}, which is no {edition} ISO on R2")
    releases = {name: release for name in on_r2 if (release := release_of(name, edition))}
    for name in (new_iso, offered):
        if name not in releases:
            raise Refused(f"{name} is not on R2, or is no release ISO of {edition}")
    oldest_first = sorted(releases, key=releases.__getitem__)
    highest_of_line = {releases[name][0]: name for name in oldest_first}  # the later, higher one wins
    kept = {new_iso, offered, *oldest_first[-2:], *highest_of_line.values()}
    return [name for name in oldest_first if name not in kept]


def main() -> int:
    parser = argparse.ArgumentParser(prog="r2_keep.py", allow_abbrev=False,
                                     description="Print the old ISOs of an edition that may leave Cloudflare R2.")
    parser.add_argument("edition", choices=EDITIONS)
    parser.add_argument("new_iso", metavar="NEW_ISO", help="the ISO that was just uploaded")
    parser.add_argument("--offered", metavar="URL", required=True, help="where the site's download button leads now")
    given = parser.parse_args()
    try:
        names = not_needed(given.edition, given.new_iso, given.offered, (line.rstrip("\n") for line in sys.stdin))
    except Refused as refused:
        print(f"r2_keep.py: nothing is deleted: {refused}", file=sys.stderr)
        return 1
    sys.stdout.write("".join(f"{name}\n" for name in names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
