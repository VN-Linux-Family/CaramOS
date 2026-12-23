"""The accounts that were there before the handover, and its done marker (design 4.3 and 4.5, step 5).

caramos-settings-common brings steps that change a value in accounts that exist already; its runner
(/usr/lib/caramos/user-steps) starts at each login and has to know which accounts those are and which steps they do not
need. The handover tells it in /var/lib/caramos/accounts.json: the accounts of /etc/passwd, and for each desktop the
baseline, the last step whose change the migrations have already made in them. An account made later is not in the file
and gets the new defaults anyway. An account of a directory server is not in it either: the runner knows it by its
home, which is older than the done marker, or than accounts.json as long as the marker is not there.

/var/lib/caramos/handover-done is written last, by a call of its own: from then on the packages look after the computer
(seed.runs_on_packages). A handover that is cut before it writes accounts.json again, with a new id.

Both files are for everybody to read, and nothing is read or written in a home folder. Each has the time `now` that it
was written with, also as the file's own time, by which the runner goes: the step gives another one than the clock's
when that runs behind.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from itertools import islice
from pathlib import Path
from typing import Any
from uuid import uuid4

from .desktop import KNOWN
from .ledger import fsync_directory, replace_file
from .seed import HANDOVER_DONE, SEED_SOURCE

# Relative to the root, like seed.HANDOVER_DONE.
ACCOUNTS = Path("var/lib/caramos/accounts.json")
STEPS = Path("usr/share/caramos/user-steps")
PASSWD = Path("etc/passwd")
LOGIN_DEFS = Path("etc/login.defs")
# What useradd takes when /etc/login.defs does not say.
UID_LIMITS = {"UID_MIN": 1000, "UID_MAX": 60000}
MODE = "handover"
# The names that the runner takes for steps (caramos_user_steps/steps.py).
STEP_RE = re.compile(r"^([0-9]{4})-(all|cinnamon|xfce)-(.*)\.py$", re.DOTALL)
# How a step names the migration that makes the same change (packages/caramos-desktop/README.md), and in how many of
# its first lines.
MIGRATION_RE = re.compile(r"^# migration: (\S+)\s*$")
HEAD_LINES = 20
# The end of the temporary file's name.
TEMPORARY = ".tmp"


def accounts(root: Path = Path("/")) -> dict[int, str]:
    """uid → name of the people in /etc/passwd: UID_MIN to UID_MAX of /etc/login.defs.

    The file itself, never getent or Python's pwd: a slow directory server must not hold a start.
    """

    limits = _uid_limits(root)
    # A full name typed in an old encoding must not keep everybody out of the list.
    text = (root / PASSWD).read_bytes().decode("utf-8", "surrogateescape")
    found: dict[int, str] = {}
    for line in text.split("\n"):
        fields = line.lstrip().split(":")
        # glibc skips comments and the "+" and "-" lines of NIS. A name that is empty would make the runner refuse the
        # whole file.
        if len(fields) < 3 or not fields[0] or fields[0][0] in "#+-" or not _number(fields[2]):
            continue
        uid = int(fields[2])
        if limits["UID_MIN"] <= uid <= limits["UID_MAX"]:
            # Two names for one uid: a login gets the first.
            found.setdefault(uid, fields[0])
    return found


def _uid_limits(root: Path) -> dict[str, int]:
    limits = dict(UID_LIMITS)
    try:
        text = (root / LOGIN_DEFS).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return limits
    for line in text.splitlines():
        words = line.split()
        if len(words) == 2 and words[0] in limits and _number(words[1]):
            limits[words[0]] = int(words[1])
    return limits


def _number(text: str) -> bool:
    return text.isascii() and text.isdigit()


def baseline(steps: Path, ledger: dict[str, Any] | None) -> dict[str, int]:
    """For each desktop the number of the last step that the accounts of this computer do not need: 0, or the one
    before the first step that names no migration, or one that did not run here.

    A migration that the handover made superseded has changed no account, so its step still has to run in all of them.
    One for the other desktop is recorded as if it had run; so a step names only a migration without "desktops"
    (test_every_step_names_its_migration_or_none in packages/caramos-desktop).
    """

    records = (ledger or {}).get("applied_migrations", [])
    ran = {record["id"] for record in records if record.get("source") != SEED_SOURCE}
    found = {}
    for desktop in KNOWN:
        found[desktop] = 0
        for number, path in _steps(steps, desktop):
            if _migration(path) not in ran:
                break
            found[desktop] = number
    return found


def _steps(folder: Path, desktop: str) -> list[tuple[int, Path]]:
    """The steps of this desktop and those of every desktop, in number order; none without the folder."""

    try:
        names = os.listdir(folder)
    except OSError:
        return []
    matches = [match for match in map(STEP_RE.match, names) if match and match[2] in ("all", desktop)]
    return sorted((int(match[1]), folder / match[0]) for match in matches if (folder / match[0]).is_file())


def _migration(step: Path) -> str | None:
    try:
        with open(step, encoding="utf-8", errors="replace") as lines:
            matches = [MIGRATION_RE.match(line) for line in islice(lines, HEAD_LINES)]
    except OSError:
        return None
    return next((match[1] for match in matches if match), None)


def write(root: Path, *, ledger: dict[str, Any] | None, now: str) -> None:
    """Write accounts.json: the accounts of now, the baseline from the ledger and the steps installed under `root`,
    and a new id, by which the runner tells that an account has not been through this file yet."""

    _write(root / ACCOUNTS, {
        "schema": 1,
        # On a line of its own (indent=1 below), and the first "id" there is: the login snippet reads it in shell.
        "id": str(uuid4()),
        "system": MODE,
        "recorded_at": now,
        "baseline": baseline(root / STEPS, ledger),
        "accounts": {str(uid): {"user": user, "mode": MODE} for uid, user in sorted(accounts(root).items())},
    }, now)


def write_done(root: Path, *, release: str, now: str) -> None:
    """Write the done marker, the last thing the handover to `release` does. The runner takes the time of the file for
    the time of the handover."""

    _write(root / HANDOVER_DONE, {"schema": 1, "release": release, "at": now}, now)


def _write(path: Path, data: dict[str, Any], now: str) -> None:
    """Replace the file atomically and durably (ledger.replace_file), 0644, in a folder that everybody can enter: an
    account that cannot read accounts.json waits for its steps at every login."""

    folder = path.parent
    new = not folder.exists()
    folder.mkdir(mode=0o755, parents=True, exist_ok=True)
    folder.chmod(0o755)
    if new:
        fsync_directory(folder.parent)
    replace_file(path, (json.dumps(data, indent=1) + "\n").encode("ascii"), TEMPORARY,
                 datetime.fromisoformat(now).timestamp())
