# migration: none
"""Mint's welcome window stays away from accounts that CaramOS 1.0 made.

/etc/skel gives a newer account the file below. An account without it saw a window of CaramOS's at each login, because a
migration rewrote Mint's program. On CaramOS 2 the program is Mint's own again and greets with "Linux Mint". Whoever ticks
"show at startup" there takes the file away and leaves its folder, so an account with the folder has chosen. One with Mint's
look back keeps Mint's window too.
"""

import os

from caramos_user_steps.convert import MINT_LOOK, NO_MINT_WELCOME
from caramos_user_steps.input_method import write


def run(session):
    flag = session.home / NO_MINT_WELCOME
    if not any(os.path.lexists(path) for path in (flag.parent, session.home / MINT_LOOK)):
        write(flag, b"")
        session.log("Mint's welcome window stays away")
