"""Which computer may go to CaramOS 2.x: the one table (design of the upgrade, section 3).

It reads dpkg's database and no file with a name of the release in it: those carry CaramOS's own words, and after a run of
Mint's upgrade tool they still say noble (upgrade-facts.md, 5.2)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from caramos_convert.view import View

from . import mint

EDITIONS = ("cinnamon", "xfce")
COMMON = "caramos-settings-common"
# caramos-ota has begun to hand the computer over to the packages of 1.7, and has not finished.
HANDOVER = Path("var/lib/caramos-ota/handover-begun")
# caramos-convert is still at work, or was cut.
CONVERTING = Path("var/lib/caramos/converting")
MINT_TOOL = Path("var/lib/linuxmint")
# 13ubuntu10mint22.3.0, 14ubuntu6mint27.0.2
BASE_FILES = re.compile(r"mint(\d+)\.(\d+)")
# The release of Mint that Mint's own upgrade begins at.
MINT_BEFORE, MINT_AFTER = (22, 3), 27


@dataclass(frozen=True)
class Answer:
    """`code` is empty when the computer may go. The edition is known then, `cinnamon` or `xfce`."""

    code: str
    edition: str = ""


def ask(view: View, architecture: str) -> Answer:
    """The first line that fits counts:

    arch         not amd64
    not-caramos  no package of CaramOS's desktop, and no caramos-ota
    done         CaramOS 2.x already
    byhand       Mint's own tool was at work here: begun, or finished
    converting   caramos-convert has not finished
    handover     CaramOS 1.x that does not get its changes from packages yet, or whose handover is half done
    edition      neither Cinnamon nor Xfce
    mint-older   the Linux Mint below it is a 22, 22.1 or 22.2
    base         another system below it
    """
    if architecture != "amd64":
        return Answer("arch")
    here = {name for name, (_, state) in view.states().items() if state not in ("config-files", "not-installed")}
    if not {"caramos-ota", COMMON} & here:
        return Answer("not-caramos")
    versions = view.versions()
    base = BASE_FILES.search(versions.get("base-files", ""))
    release = (int(base[1]), int(base[2])) if base else (0, 0)
    if release[0] >= MINT_AFTER and COMMON in here and is_new_caramos(versions.get(COMMON, "")):
        return Answer("done")
    codename = mint.table()["to"]["mint"]
    if release[0] >= MINT_AFTER or any((view.root / MINT_TOOL).glob(f"mintupgrade-{codename}.*")):
        return Answer("byhand")
    if (view.root / CONVERTING).exists():
        return Answer("converting")
    if COMMON not in here or (view.root / HANDOVER).exists():
        return Answer("handover")
    edition = _edition(here)
    if not edition:
        return Answer("edition")
    if release != MINT_BEFORE:
        return Answer("mint-older" if release[0] == MINT_BEFORE[0] and release < MINT_BEFORE else "base", edition)
    return Answer("", edition)


def is_new_caramos(version: str) -> bool:
    return re.match(r"(?:\d+:)?[2-9]", version) is not None


def is_new_mint(version: str) -> bool:
    """Of base-files."""
    match = BASE_FILES.search(version)
    return match is not None and int(match[1]) >= MINT_AFTER


def _edition(here: set[str]) -> str:
    """Somebody can add the other desktop: the metapackage counts first, then the settings, then Mint's own mark."""
    left = list(EDITIONS)
    for form in ("caramos-desktop-{}", "caramos-settings-{}", "mint-info-{}"):
        found = [edition for edition in left if form.format(edition) in here]
        if len(found) == 1:
            return found[0]
        left = found or left
    return ""
