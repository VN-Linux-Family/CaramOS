"""What a migration can answer besides "done" and "failed": not yet, or not on this computer (design 4.5 of
docs/caramos-1.7-packages/design.md). MIGRATIONS.md tells when to use which, and has the codes.

A timestamp migration raises MigrationPending from run() when it cannot run now though nothing went wrong: its turn in
the rollout has not come, its packages are not published yet, the disk is full. The runner does not record it as done
and runs the migrations after it; the version stays, and the next update runs it again (runner.MigrationsPending).
Raise it before anything changed, or where running again from the start is safe. When something has changed already
and what comes after must not run before this one is done, set `ends_plan` on it.

It raises MigrationRefused when this computer cannot do the change, and nothing has been changed. That is an error,
and the run ends as failed; but unlike every other error it does not stop the plan.
"""

from __future__ import annotations


class MigrationPending(Exception):
    """This migration waits. reason: a code of caramos_ota.auto_update.REASONS, which the Update Center words and the
    daily count reports; any other is a bug (ValueError, so the migration fails). detail: text or an exception, for
    the OTA log and state.json. It stays on this computer: the Update Center makes its own words of what it says for
    some codes (the packages that are held, the drive that is full), and the daily count never sends it."""

    # True on one that is raised after the migration has begun to change the computer: the runner records the wait and
    # runs nothing after it.
    ends_plan = False

    def __init__(self, reason: str, detail: str = "") -> None:
        # Imported here: the runner's package is also loaded at logins and by package scripts, which never need it.
        from caramos_ota.auto_update import REASONS

        if reason not in REASONS:
            raise ValueError(f"unknown reason to wait: {reason!r} (known: {', '.join(REASONS)})")
        self.reason = reason
        self.detail = str(detail)
        super().__init__(f"{reason}: {self.detail}" if self.detail else reason)


class MigrationRefused(Exception):
    """This computer cannot do the change, and nothing has been changed; its text says why, for the log and the page
    of a failed update. The runner does not record the migration as done and runs the ones after it. At the end the
    run is a failed one, with the text of the first refusal, also when another migration waits; the version stays."""
