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
# Bytes of one file that are read. An account can make a file as large as it likes, and it is read into the memory of root. The
# first appointment stands near the beginning.
MOST = 4 << 20


def in_use(root: Path) -> bool:
    silent: set[int] = set()
    people = accounts.people_at_home(root, silent=silent)
    homes = [root / home.lstrip("/") for uid, (_, home, _) in people.items() if uid not in silent]
    # An account of a domain is only in the list of its server, but its home is here.
    return any(map(_has_any, [*homes, *computer.homes_of_strangers(root)]))


def _has_any(home: Path) -> bool:
    try:
        return (os.path.lexists(home / CLOSED)
                or any(map(_has_appointments, home.glob(APPOINTMENTS)))
                or any(line.strip().replace(b" ", b"").lower() == b"calendarenabled=true" for line in _read(home / ONLINE).splitlines())
                or any(_is_online(_read(path).splitlines()) for path in home.glob(ADDED)))
    except OSError:
        return False


def _has_appointments(path: Path) -> bool:
    """Also when the file goes on after what was read: then nobody knows, and the calendar stays."""
    text = _read(path)
    return len(text) >= MOST or any(line.strip().startswith(ONE) for line in text.splitlines())


def _is_online(lines: list[bytes]) -> bool:
    here = False
    for line in map(bytes.strip, lines):
        if line.startswith(b"["):
            here = line == b"[Calendar]"
        elif here and line.startswith(b"BackendName="):
            return line.partition(b"=")[2] not in ON_THIS_COMPUTER
    return False


def _read(path: Path) -> bytes:
    """The first MOST bytes of a file that an account can put there: no link, no pipe that nobody writes into, no device."""
    try:
        with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as file:
            return file.read(MOST) if stat.S_ISREG(os.fstat(file.fileno()).st_mode) else b""
    except OSError:
        return b""
