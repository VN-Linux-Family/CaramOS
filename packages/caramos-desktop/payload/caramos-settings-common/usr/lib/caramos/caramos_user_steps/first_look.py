"""A converted account starts as the first account of a computer installed from the ISO does (decided 23/12/2026).

A new account gets CaramOS Looks' mark ~/.config/caramos/look/first-run from /etc/skel (caramos-ota). At its first login
caramos-ota's /etc/X11/Xsession.d/97caramos-look-first-login puts CaramOS's look in dark on it before the desktop starts,
and `caramos-customize --first-run` asks "Chọn giao diện quen thuộc" once, a few seconds in. An account of Linux Mint
never had the mark: it would start in the packages' light defaults and never be asked.

So after a conversion that gave the account CaramOS's new defaults, the runner gives it the same mark, with the bytes of
/etc/skel, and 97caramos-user-steps sources caramos-ota's snippet once more in the same login, because that one ran before
the runner. Everything after that is caramos-ota's own, as on the ISO: the look, the question, and the mark taken away.

No mark for an account that keeps the desktop of an earlier CaramOS (convert returned False), that has a record of a look
already (~/.config/caramos/look/active.json, also one that shows CaramOS's own look), or whose conversion failed or was
given up. Nor without caramos-ota's mark in /etc/skel: then there is nobody to ask. The way back
(caramos-restore-mint-look, restore.py) moves the mark aside with the other files of Looks, so an account that took it is
not asked. A mark that cannot be written costs the question, never the conversion.

A login that ends between the stamp of the conversion and the mark (the time limit, a power cut) leaves the line `look` in
the stamp, and the next login asks. The person has worked in the account since, so it gets the mark of an update's
invitation (engine.INVITE of caramos-ota): the look on the screen stays until they pick one.
"""

from __future__ import annotations

import os
from pathlib import Path

from .session import Session
from .stamp import make_folder, read_regular, write_file

MARK = Path(".config/caramos/look/first-run")
ACTIVE = Path(".config/caramos/look/active.json")
MINT_LOOK = Path(".config/caramos/mint-look")
SKEL_MARK = Path("etc/skel") / MARK
MAX_BYTES = 64 * 1024
# engine.INVITE of caramos-ota: asked, and nothing changes before the answer.
INVITATION = b"invite\n"


def places(session: Session) -> list[Path]:
    """Where this writes in a home (convert.places names it for caramos-convert's rehearsal)."""
    return [session.home / MARK]


def invite(session: Session, root: Path = Path("/"), *, late: bool = False) -> bool:
    """The mark of a new account, after a conversion that reset the account. -> whether it is there now. `late`: at a
    login after the one that converted it."""
    try:
        if os.path.lexists(session.home / MINT_LOOK):
            session.log("first look: the account has Linux Mint's look back, it is not asked")
            return False
        if os.path.lexists(session.home / ACTIVE) or os.path.lexists(session.home / MARK):
            session.log("first look: the account has a record of CaramOS Looks, it is not asked")
            return False
        try:
            text = read_regular(root / SKEL_MARK, MAX_BYTES)
        except FileNotFoundError:
            session.log("first look: /etc/skel has no mark of CaramOS Looks, the account is not asked")
            return False
        make_folder((session.home / MARK).parent)
        write_file(session.home / MARK, INVITATION if late else text, 0o644)
    except OSError as error:
        session.log(f"first look: the account is not asked: {error}")
        return False
    session.log("first look: the account is asked as a new one")
    return True
