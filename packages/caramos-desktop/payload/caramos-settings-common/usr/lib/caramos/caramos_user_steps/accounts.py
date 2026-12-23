"""What the system says about its accounts (S7) and since when it runs on packages (design 4.3, 4.5).

/var/lib/caramos/accounts.json is written by the handover and by the conversion, never here. The time of the
handover's done marker, or of the seeding record of a system built from packages, tells an old home from a new one;
without either (a handover that was cut before its marker), the time of accounts.json does.

A computer that is being converted from Linux Mint says so with two files (CONVERTING): the conversion's journal, and
the mark that stays until the restart. The conversion makes the mark before it removes the journal.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ACCOUNTS = Path("var/lib/caramos/accounts.json")
HANDOVER_DONE = Path("var/lib/caramos/handover-done")
LEDGER = Path("var/lib/caramos-ota/migrations.json")
# In this order: read the other way round, the journal could go after the look at a mark that was not there yet.
CONVERTING = (Path("var/lib/caramos/converting"), Path("run/caramos-convert/converted"))
MODES = ("handover", "converted")
# The id goes into the stamp's "accounts" line and is read there by the shell: one word, nothing that needs quoting.
ID_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z-]{0,63}$")
# accounts.json is small; a file far bigger than any real one is not read into memory.
MAX_BYTES = 4 * 1024 * 1024


class AccountsError(Exception):
    """accounts.json is there but cannot be read, or is not what S7 describes."""


@dataclass(frozen=True)
class Entry:
    user: str
    mode: str


@dataclass(frozen=True)
class Accounts:
    id: str
    system: str
    recorded_at: str = ""
    baseline: dict[str, int] = field(default_factory=dict)
    accounts: dict[int, Entry] = field(default_factory=dict)

    def entry(self, uid: int, user: str) -> Entry | None:
        """The entry of this account: an entry with another name belongs to an earlier account with that uid."""
        entry = self.accounts.get(uid)
        if entry is None or entry.user != user:
            return None
        return entry


def read_accounts(path: Path) -> Accounts | None:
    """accounts.json at `path`; None when there is no file. AccountsError when it cannot be read or is malformed."""
    try:
        with open(path, "rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise AccountsError(f"cannot read: {error.strerror}") from None
    if len(raw) > MAX_BYTES:
        raise AccountsError("too big")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise AccountsError("not JSON") from None
    return _parse(data)


def _parse(data: object) -> Accounts:
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise AccountsError("not schema 1")
    ident = data.get("id")
    if not isinstance(ident, str) or not ID_RE.match(ident):
        raise AccountsError("no valid id")
    system = data.get("system")
    if system not in MODES:
        raise AccountsError("no valid system")
    recorded_at = data.get("recorded_at", "")
    if not isinstance(recorded_at, str):
        raise AccountsError("recorded_at is not text")
    baseline_data = data.get("baseline", {})
    if not isinstance(baseline_data, dict):
        raise AccountsError("baseline is not an object")
    baseline: dict[str, int] = {}
    for desktop, number in baseline_data.items():
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise AccountsError("a baseline is not a step number")
        baseline[desktop] = number
    accounts_data = data.get("accounts", {})
    if not isinstance(accounts_data, dict):
        raise AccountsError("accounts is not an object")
    accounts: dict[int, Entry] = {}
    for uid, value in accounts_data.items():
        if not isinstance(uid, str) or not uid.isascii() or not uid.isdigit():
            raise AccountsError("an account key is not a uid")
        if not isinstance(value, dict):
            raise AccountsError("an account is not an object")
        user, mode = value.get("user"), value.get("mode")
        if not isinstance(user, str) or not user or mode not in MODES:
            raise AccountsError("an account has no user or no valid mode")
        accounts[int(uid)] = Entry(user, mode)
    return Accounts(ident, system, recorded_at, baseline, accounts)


def _seeded(root: Path) -> dict | None:
    """The seeding record of the migration ledger (a system built from packages), or None."""
    try:
        with open(root / LEDGER, "rb") as stream:
            ledger = json.loads(stream.read(MAX_BYTES).decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    seeded = ledger.get("seeded") if isinstance(ledger, dict) else None
    return seeded if isinstance(seeded, dict) else None


def _parse_time(text: object) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        # caramos-ota writes local time with its offset; a time without one is read as the machine's local time.
        when = when.astimezone()
    return when


def reference_date(root: Path) -> datetime | None:
    """Since when the system runs on packages: the time of the handover's done marker, else the seeding record, else
    the time of accounts.json. The handover writes that file just before its marker; cut between the two, the system
    counts as ready (system_ready), and without a date every old home that is not listed would be stamped as new."""
    when = _file_time(root / HANDOVER_DONE)
    if when is None:
        seeded = _seeded(root)
        when = _parse_time(seeded.get("at")) if seeded is not None else None
    return when if when is not None else _file_time(root / ACCOUNTS)


def _file_time(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(os.stat(path).st_mtime, timezone.utc)
    except (OSError, ValueError, OverflowError):
        return None


def converting(root: Path) -> bool:
    """Whether a conversion is going on, or the computer still runs what it ran before one."""
    return any(os.path.lexists(root / path) for path in CONVERTING)


def system_ready(root: Path) -> bool:
    """Whether the system can tell old accounts from new ones: accounts.json, the done marker or a seeded ledger."""
    return os.path.lexists(root / ACCOUNTS) or os.path.lexists(root / HANDOVER_DONE) or _seeded(root) is not None
