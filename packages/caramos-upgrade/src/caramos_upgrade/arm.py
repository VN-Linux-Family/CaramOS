"""The stage `arm`: from the way back that is made to the restart, and all of it taken back again.

The next start of the computer goes into the upgrade when /system-update is there (systemd.offline-updates(7)). The journal
comes first and the link last, and disarm() goes the other way round. So a link of ours always has its journal, and after a
cut in between the next start (offline.py) finds a journal in the stage `arm` without a link and disarms.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from caramos_convert.journal import sync_folder, temporary

from . import cuts, journal, wayback
from .journal import ARM, Journal
from .view import WORK

log = logging.getLogger("caramos_upgrade")

LINK, OTHER_LINK = Path("system-update"), Path("etc/system-update")


def others_link(root: Path) -> str:
    """Another program's update that waits for the next start. systemd runs one at a time, and this one can wait."""
    return next((f"/{link}" for link in (LINK, OTHER_LINK) if os.path.lexists(root / link) and not _is_ours(root / link)), "")


def _is_ours(link: Path) -> bool:
    return link.is_symlink() and os.readlink(link) == str(WORK)


def is_armed(root: Path) -> bool:
    return _is_ours(root / LINK)


def arm(root: Path, made: Journal) -> None:
    journal.write(root, made)
    new = temporary(root / LINK)
    new.unlink(missing_ok=True)
    cuts.point("link", root)
    new.symlink_to(WORK)
    os.replace(new, root / LINK)
    sync_folder(root)
    log.info("the next start of this computer goes into the upgrade")


def disarm(root: Path) -> bool:
    """The computer as it was before the stage: no link, no way back, no journal. False when it is too late for that, or
    when there was nothing. The download and what was rehearsed stay. Can be done again after a cut."""
    made = journal.read(root)
    if made is None or made.stage != ARM:
        return False
    for link in (root / LINK, temporary(root / LINK)):
        if _is_ours(link):
            cuts.point("link", root)
            link.unlink()
    sync_folder(root)
    cuts.point("way-back", root)
    wayback.forget(root)
    journal.remove(root)
    log.info("the upgrade was taken back before it began")
    return True


def sessions(root: Path) -> dict[str, str]:
    """What each account chose at its last login, from the files of AccountsService that LightDM asks."""
    found = {}
    folder = root / "var/lib/AccountsService/users"
    for path in sorted(folder.glob("*")) if folder.is_dir() else ():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            key, _, value = line.partition("=")
            if key in ("Session", "XSession") and value.strip():
                found.setdefault(path.name, value.strip())
    return found
