"""A migration's third outcome: not yet (design 4.5 of docs/caramos-1.7-packages/design.md).

A timestamp migration raises MigrationPending from run() when it cannot run now though nothing went wrong: its turn in
the rollout has not come, its packages are not published yet, the disk is full. The runner does not record it as done
and runs the migrations after it; the version stays, and the next update runs it again (runner.MigrationsPending).
Raise it before anything changed, or where running again from the start is safe. MIGRATIONS.md has the codes.
"""

from __future__ import annotations


class MigrationPending(Exception):
    """This migration waits. reason: a code of caramos_ota.auto_update.REASONS, which the Update Center words and the
    daily count reports; any other is a bug (ValueError, so the migration fails). detail: text or an exception, for
    the OTA log and state.json, never shown."""

    def __init__(self, reason: str, detail: str = "") -> None:
        # Imported here: the runner's package is also loaded at logins and by package scripts, which never need it.
        from caramos_ota.auto_update import REASONS

        if reason not in REASONS:
            raise ValueError(f"unknown reason to wait: {reason!r} (known: {', '.join(REASONS)})")
        self.reason = reason
        self.detail = str(detail)
        super().__init__(f"{reason}: {self.detail}" if self.detail else reason)
