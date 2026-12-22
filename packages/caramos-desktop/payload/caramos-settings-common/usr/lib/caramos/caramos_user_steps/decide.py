"""What the runner does with this account at this login (design 4.3): the first rule that fits.

1. Listed with its name as `converted`, and the stamp's `accounts` line lacks this accounts.json's id: `convert`,
   whatever else the stamp says (a /home kept from an earlier CaramOS, or a conversion that was cut). Never a
   comparison of times: a clock that runs behind would convert the account, and reset its settings, at every login.
2. A stamp line for this desktop: `run` from it.
3. The system cannot tell yet who is who (packages there, handover not finished), or accounts.json is broken: `wait`.
   Guessing would restart old accounts at step 0.
4. Listed with its name as `handover`: `run` from the baseline.
5. The home holds CaramOS state older than the handover (or the seeding): treated as listed with the mode `system`
   of accounts.json (rule 1 or 4), or `handover` with baseline 0 without accounts.json. A wrong clock can put an
   account here once, never twice: afterwards it has a stamp.
6. A new account: `stamp` at the latest step; no step runs, it already has the new defaults.
"""

from __future__ import annotations

from dataclasses import dataclass

from .accounts import Accounts, AccountsError
from .stamp import Stamp

CONVERT = "convert"
RUN = "run"
WAIT = "wait"
STAMP = "stamp"


@dataclass(frozen=True)
class Account:
    uid: int
    user: str
    desktop: str


@dataclass(frozen=True)
class Decision:
    action: str
    start: int
    why: str


def decide(
    *,
    stamp: Stamp,
    latest: int,
    account: Account,
    home_older: bool,
    accounts: Accounts | AccountsError | None,
    ready: bool,
) -> Decision:
    """`accounts` is what read_accounts gave: the file, None without one, or the AccountsError it raised."""
    valid = accounts if isinstance(accounts, Accounts) else None
    entry = valid.entry(account.uid, account.user) if valid is not None else None
    if valid is not None and entry is not None and entry.mode == "converted" and stamp.accounts != valid.id:
        return Decision(CONVERT, 0, "listed as converted")
    line = stamp.desktops.get(account.desktop)
    if line is not None:
        return Decision(RUN, line.number, "stamped")
    if not ready:
        return Decision(WAIT, 0, "waiting: the handover is not finished")
    if isinstance(accounts, AccountsError):
        return Decision(WAIT, 0, f"waiting: accounts.json is broken ({accounts})")
    if valid is not None and entry is not None:
        # mode handover; a converted entry whose id the stamp holds has been converted (both desktops stamped).
        return Decision(RUN, valid.baseline.get(account.desktop, 0), f"listed as {entry.mode}")
    if home_older:
        if valid is None:
            return Decision(RUN, 0, "old home, no accounts.json")
        if valid.system == "converted" and stamp.accounts != valid.id:
            return Decision(CONVERT, 0, "old home on a converted system")
        return Decision(RUN, valid.baseline.get(account.desktop, 0), f"old home on a {valid.system} system")
    return Decision(STAMP, latest, "new account")
