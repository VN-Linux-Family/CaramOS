"""Whether somebody on this computer keeps appointments in the calendar of today.

Linux Mint 27 brings another calendar, which begins empty: it never reads the place of the old one. Where there are
appointments the old calendar stays, and it alone, so that "Lịch" in the menu goes on to open them. Files are only read, and
nothing of what is in them is told or written down, not even into the log."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from caramos_convert import accounts

from . import computer

OLD, NEW = "gnome-calendar", "clockenstein-calendar"
# From the home of an account. Each calendar on this computer has a folder of its own.
APPOINTMENTS = ".local/share/evolution/calendar/*/calendar.ics"
ONE = (b"BEGIN:VEVENT", b"BEGIN:VTODO")
# The accounts of Google, Nextcloud and others, and calendars that were added by their address.
ONLINE = ".config/goa-1.0/accounts.conf"
ADDED = ".config/evolution/sources/*.source"
ON_THIS_COMPUTER = {b"local", b"contacts", b"weather"}
# In a home that is encrypted and closed now, nobody can say. Then the calendar stays.
CLOSED = "Access-Your-Private-Data.desktop"


def in_use(root: Path) -> bool:
    silent: set[int] = set()
    people = accounts.people_at_home(root, silent=silent)
    homes = [root / home.lstrip("/") for uid, (_, home, _) in people.items() if uid not in silent]
    # An account of a domain is only in the list of its server, but its home is here.
    return any(map(_has_any, [*homes, *computer.homes_of_strangers(root)]))


def _has_any(home: Path) -> bool:
    try:
        return (os.path.lexists(home / CLOSED)
                or any(line.startswith(ONE) for path in home.glob(APPOINTMENTS) for line in _lines(path))
                or any(line.replace(b" ", b"").lower() == b"calendarenabled=true" for line in _lines(home / ONLINE))
                or any(_is_online(_lines(path)) for path in home.glob(ADDED)))
    except OSError:
        return False


def _is_online(lines: list[bytes]) -> bool:
    here = False
    for line in lines:
        if line.startswith(b"["):
            here = line == b"[Calendar]"
        elif here and line.startswith(b"BackendName="):
            return line.partition(b"=")[2] not in ON_THIS_COMPUTER
    return False


def _lines(path: Path) -> list[bytes]:
    """Of a file that an account can put there: no link, no pipe that nobody writes into, no device."""
    try:
        with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as file:
            return [line.strip() for line in file] if stat.S_ISREG(os.fstat(file.fileno()).st_mode) else []
    except OSError:
        return []
