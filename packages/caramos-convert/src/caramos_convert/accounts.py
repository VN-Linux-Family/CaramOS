"""/var/lib/caramos/accounts.json: the accounts that were there before CaramOS (S7 of plan-phase-2b.md). Each of them gets
the look of CaramOS at its next login; one that is made later has it from the beginning.

It is on the disk before a package of CaramOS is configured: they seed the ledger, and without this file an account that
logs in right then would be taken for a new one and never converted.
"""

from __future__ import annotations

import errno
import json
import stat
from datetime import datetime
from pathlib import Path

from . import cut
from .journal import STATE, replace_file, sync_folder, temporary

ACCOUNTS = STATE / "accounts.json"
MODE = "converted"
FIRST_UID, LAST_UID = 1000, 59999
NOT_THERE = (errno.ENOENT, errno.ENOTDIR, errno.ELOOP)


def write(root: Path, ident: str) -> None:
    """Write the file for the conversion with this id, unless it is there: a stage that is repeated keeps the first list."""
    if _ident(root) == ident:
        return
    data = {
        "schema": 1,
        # On a line of its own (indent=1 below): the login snippet reads it in shell.
        "id": ident,
        "system": MODE,
        # For people.
        "recorded_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "baseline": {},
        "accounts": {str(uid): {"user": user, "mode": MODE} for uid, user in sorted(_people(root).items())},
    }
    cut.point("accounts", root)
    replace_file(root / ACCOUNTS, json.dumps(data, indent=1) + "\n")


def remove(root: Path, ident: str) -> None:
    """Take back what write() did. The caller has the point for a cut."""
    path = root / ACCOUNTS
    if _ident(root) == ident:
        path.unlink()
        sync_folder(path.parent)
    temporary(path).unlink(missing_ok=True)


def _ident(root: Path) -> str | None:
    try:
        data = json.loads((root / ACCOUNTS).read_text(encoding="utf-8"))
    except (OSError, RecursionError, ValueError):
        return None
    return data.get("id") if isinstance(data, dict) else None


def _people(root: Path) -> dict[int, str]:
    """uid -> name of everybody in /etc/passwd with a home that exists. The file itself, and no question to a directory
    service, which could keep the start of the computer waiting: the runner knows such an account by its old home."""
    return {uid: user for uid, (user, _, _) in people_at_home(root).items()}


def people_at_home(root: Path) -> dict[int, tuple[str, str, int | None]]:
    """_people with the home of each, as /etc/passwd writes it, and the group (homes.py looks into the homes)."""
    found: dict[int, tuple[str, str, int | None]] = {}
    # A full name typed in an old encoding must keep nobody out.
    for line in (root / "etc/passwd").read_bytes().decode("utf-8", "surrogateescape").split("\n"):
        fields = line.split(":")
        # The lines of NIS begin with + or -.
        if len(fields) < 7 or not fields[0] or fields[0][0] in "#+-" or not (fields[2].isascii() and fields[2].isdigit()):
            continue
        uid, home = int(fields[2]), fields[5]
        if FIRST_UID <= uid <= LAST_UID and home.startswith("/") and _is_there(root / home.lstrip("/")):
            # Of two names for one uid a login gets the first.
            gid = int(fields[3]) if fields[3].isascii() and fields[3].isdigit() else None
            found.setdefault(uid, (fields[0], home, gid))
    return found


def _is_there(home: Path) -> bool:
    """A home that is a file system of the person's own (gocryptfs, sshfs) refuses even root, so it is there.
    Path.is_dir() says False for such a one since Python 3.14; before, it raised."""
    try:
        return stat.S_ISDIR(home.stat().st_mode)
    except OSError as error:
        return error.errno not in NOT_THERE
