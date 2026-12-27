"""Migration discovery and execution for CaramOS OTA."""

from __future__ import annotations

import dataclasses
import importlib.util
import os
import sys
import time
from dataclasses import dataclass, field
from types import ModuleType

from caramos_ota.constants import STATE_DIR
from caramos_ota.logging_utils import log_error, log_info

from .context import MigrationContext
from .desktop import applies, current_desktop, superseded_here
from .ledger import applied_ids, bootstrap_ledger, mark_applied
from .registry import (
    MigrationDescriptor,
    MigrationPlan,
    MigrationRegistryError,
    discover_migrations,
    for_this_series,
    resolve_plan,
    version_lt,
)
from .state import (
    mark_migration_complete,
    mark_migration_running,
    mark_transaction_failed,
    mark_transaction_pending,
    mark_transaction_stopped,
    mark_transaction_success,
    start_transaction,
)

# The update at start-up, before the login screen (caramos_ota.auto_update.boot_run), gives the migrations a time
# limit, in seconds since the epoch: no migration starts after it. What ran stays done in the ledger; the rest runs at
# the next start. A migration that started before the limit finishes.
DEADLINE_ENV = "CARAMOS_OTA_DEADLINE"


# Migrations change system applets that CaramOS Looks' looks run patched copies of (the Start menu, the taskbar): the
# copies are made again at the next login (etc/X11/Xsession.d/97caramos-look-refresh, debian/postinst).
LOOK_SOURCES_CHANGED = STATE_DIR / "look-sources-changed"


def look_sources_changed() -> None:
    try:
        LOOK_SOURCES_CHANGED.touch()
    except OSError:
        pass


class MigrationRunnerError(RuntimeError):
    """Raised when migration discovery or execution fails safely."""


class MigrationsLeftForLater(MigrationRunnerError):
    """The time limit (DEADLINE_ENV) came before every pending migration ran."""


class MigrationsPending(MigrationRunnerError):
    """The plan ended without a failure, but some migrations wait (caramos_ota_update.pending): items has the id, the
    reason and the detail of each. The version stays, and the next update runs them again."""

    def __init__(self, items: list[dict[str, str]]) -> None:
        super().__init__("; ".join(f"{item['id']}: {item['reason']}" for item in items))
        self.items = items


def waits(error: Exception) -> bool:
    """The error of a migration that waits: a MigrationPending. The migration that raised it has loaded its module,
    caramos_ota_update.pending; the runner does not. caramos_ota.cli loads the runner when it starts, and a broken
    module must not stop the update that brings its fix. A migration that cannot load it fails, as up to 1.6."""

    return isinstance(error, getattr(sys.modules.get(f"{__package__}.pending"), "MigrationPending", ()))


def refused(error: Exception) -> bool:
    """The error of a migration that cannot run on this computer and changed nothing: a MigrationRefused."""

    return isinstance(error, getattr(sys.modules.get(f"{__package__}.pending"), "MigrationRefused", ()))


@dataclass
class _Outcome:
    """What became of the plan so far, also when an error ends it."""

    # The release the legacy migrations reached.
    cursor: str
    # Migrations that ran to their end: not one that waits, is refused, is done by a package or is for the other
    # edition.
    ran: list[str] = field(default_factory=list)
    # The id, the reason and the detail of those that wait.
    waiting: list[dict[str, str]] = field(default_factory=list)
    # (id, text) of those that are refused.
    refused: list[tuple[str, str]] = field(default_factory=list)


def deadline(environ: dict[str, str] | None = None) -> float | None:
    """DEADLINE_ENV as a time, or None without it (every update but the one at start-up) or with a broken value."""

    value = (os.environ if environ is None else environ).get(DEADLINE_ENV, "").strip()
    try:
        return float(value) if value else None
    except ValueError:
        return None


class MigrationRunner:
    """Load and run legacy plus timestamp CaramOS migrations."""

    def __init__(self, *, context: MigrationContext) -> None:
        self.context = context

    def discover(self) -> list[MigrationDescriptor]:
        try:
            return for_this_series(discover_migrations())
        except MigrationRegistryError as exc:
            raise MigrationRunnerError(str(exc)) from exc

    def resolve_path(self, current_version: str, target_version: str) -> MigrationPlan:
        """Resolve pending migrations from current state to target."""

        descriptors = self.discover()
        try:
            ledger = bootstrap_ledger(
                current_version,
                descriptors,
                persist=not self.context.dry_run,
            )
            return resolve_plan(
                current_version,
                applied_ids=applied_ids(ledger),
                target_version=target_version,
                descriptors=descriptors,
            )
        except Exception as exc:
            raise MigrationRunnerError(str(exc)) from exc

    def run(self, *, current_version: str, target_version: str, only: str | None = None) -> None:
        """Run all pending migrations through target, or the one with the id `only`: the version of CaramOS then rises
        only when nothing else is left, else the transaction ends as one that was stopped before the others.

        A failure stops the plan; so does the time limit (MigrationsLeftForLater). A migration that waits does not: the
        others run, and MigrationsPending says at the end which ones wait. One that is refused does not either: the
        others run, and at the end the run is a failed one.
        """

        descriptors = self.discover()
        try:
            ledger = bootstrap_ledger(
                current_version,
                descriptors,
                persist=not self.context.dry_run,
            )
            plan = resolve_plan(
                current_version,
                applied_ids=applied_ids(ledger),
                target_version=target_version,
                descriptors=descriptors,
            )
        except Exception as exc:
            raise MigrationRunnerError(str(exc)) from exc

        left_out = 0
        if only is not None:
            if not any(item.migration_id == only for item in plan.migrations):
                raise MigrationRunnerError(f"{only or 'an empty id'} is not a migration that is left to run")
            # One for the other edition goes along: it is only recorded as done (_run_one), and left out it would keep
            # the version of CaramOS from rising after the handover's step alone.
            here = current_desktop()
            chosen = [item for item in plan.migrations
                      if item.migration_id == only or not applies(item.desktops, here)]
            left_out = len(plan.migrations) - len(chosen)
            plan = dataclasses.replace(plan, migrations=chosen)
        needs_release_finalization = not left_out and version_lt(current_version, plan.target_version)
        if not plan.migrations and not needs_release_finalization:
            self.context.log(f"CaramOS has no pending migrations through {plan.target_version}")
            return

        if plan.migrations:
            self.context.log("Migration plan:")
            for migration in plan.migrations:
                self.context.log(
                    f"- {migration.migration_id}: {migration.description}"
                )
        else:
            self.context.log(
                f"No pending migrations; finalizing release metadata for {plan.target_version}"
            )
        if self.context.dry_run:
            if needs_release_finalization:
                self.context.update_release_file(plan.target_version)
            self.context.log("dry-run complete; no system changes were made")
            return

        transaction_id = start_transaction(
            target_version=plan.target_version,
            migration_ids=[item.migration_id for item in plan.migrations],
        )
        outcome = _Outcome(current_version)
        limit = deadline()
        desktop = current_desktop()
        # At a start, before anyone can log in: a systemctl of a migration that waits for the start itself is let go
        # (boot_guard).
        guard = None
        if limit is not None:
            from .boot_guard import BootGuard

            guard = BootGuard(log_info)
            guard.watch()
        try:
            self._run_plan(plan, transaction_id, ledger, limit, desktop, outcome)
        finally:
            if guard is not None:
                guard.stop()
            # Each time the looks are copied again costs everybody with one up to 30 seconds at the login: not after
            # a try in which nothing changed.
            if outcome.ran:
                look_sources_changed()

        if outcome.refused:
            migration_id, message = outcome.refused[0]
            mark_transaction_failed(transaction_id=transaction_id, migration_id=migration_id, message=message)
            raise MigrationRunnerError(message)
        if outcome.waiting:
            mark_transaction_pending(transaction_id=transaction_id, pending=outcome.waiting)
            raise MigrationsPending(outcome.waiting)
        if left_out:
            message = f"only {only} was asked for; {left_out} migration(s) left for the next run"
            self.context.log(message)
            mark_transaction_stopped(transaction_id=transaction_id, message=message)
            return
        if version_lt(outcome.cursor, plan.target_version):
            self.context.update_release_file(plan.target_version)
        mark_transaction_success(transaction_id=transaction_id, installed_version=plan.target_version)

    def _run_plan(self, plan: MigrationPlan, transaction_id: str, ledger, limit: float | None, desktop: str,
                  outcome: _Outcome) -> None:
        """Each migration of the plan in turn (run()); what became of them is noted in `outcome`."""

        for index, migration in enumerate(plan.migrations):
            # Asked before each one: the handover may be a step of this plan, and the packages do what comes after it.
            superseded = superseded_here(migration, ledger)
            # Past the limit, only a migration with something to run waits; the others (for the other edition, or done
            # by a package) are recorded below.
            if (limit is not None and time.time() >= limit and applies(migration.desktops, desktop)
                    and not superseded):
                left = len(plan.migrations) - index
                message = f"time limit reached; {left} migration(s) left for the next run"
                self.context.log(f"Stopping before {migration.migration_id}: {message}")
                mark_transaction_stopped(transaction_id=transaction_id, message=message)
                raise MigrationsLeftForLater(message)
            mark_migration_running(transaction_id=transaction_id, migration_id=migration.migration_id)
            try:
                if superseded:
                    # Here, like boot_guard above: the engine starts without it.
                    from .seed import SEED_SOURCE

                    log_info(f"Skipping migration {migration.migration_id}: {migration.superseded_by} does it")
                    mark_applied(ledger, migration, source=SEED_SOURCE)
                else:
                    if self._run_one(migration):
                        outcome.ran.append(migration.migration_id)
                    if migration.legacy and migration.release is not None:
                        self.context.update_release_file(migration.release)
                        outcome.cursor = migration.release
                    mark_applied(ledger, migration)
                mark_migration_complete(transaction_id=transaction_id, migration_id=migration.migration_id)
            except Exception as exc:
                # Neither of these two goes into the ledger, so that the next update runs it again.
                if waits(exc):
                    outcome.waiting.append({"id": migration.migration_id, "reason": exc.reason,
                                            "detail": exc.detail})
                    if getattr(exc, "ends_plan", False):
                        left = len(plan.migrations) - index - 1
                        self.context.log(f"Nothing runs after {migration.migration_id} until it is done; {left} "
                                         "migration(s) left for the next run")
                        return
                    continue
                if refused(exc):
                    outcome.refused.append((migration.migration_id,
                                            f"migration {migration.migration_id} was refused: {exc}"))
                    continue
                mark_transaction_failed(
                    transaction_id=transaction_id,
                    migration_id=migration.migration_id,
                    message=str(exc),
                )
                raise

    def _run_one(self, migration: MigrationDescriptor) -> bool:
        """Whether it ran: False for one that is for the other edition."""

        desktop = current_desktop()
        if not applies(migration.desktops, desktop):
            # Recorded as done: it has nothing to change on this edition, now or later.
            log_info(f"Skipping migration {migration.migration_id}: only for {', '.join(migration.desktops)} "
                     f"(this computer: {desktop})")
            return False
        log_info(f"Starting migration {migration.migration_id}: {migration.description}")
        try:
            module = self._load_module(migration)
            self._validate_module(module, migration)
            getattr(module, "run")(self.context)
            log_info(f"Finished migration {migration.migration_id}")
            return True
        except MigrationRunnerError:
            raise
        except Exception as exc:
            if waits(exc):
                if migration.legacy:
                    # Each legacy release starts from the one before it: the chain cannot go on without this one.
                    message = f"migration {migration.migration_id} failed: a legacy migration cannot wait ({exc})"
                    log_error(message)
                    raise MigrationRunnerError(message) from exc
                log_info(f"Migration {migration.migration_id} waits: {exc}")
                raise
            if refused(exc):
                if migration.legacy:
                    message = (f"migration {migration.migration_id} failed: a legacy migration cannot be left out "
                               f"({exc})")
                    log_error(message)
                    raise MigrationRunnerError(message) from exc
                log_error(f"Migration {migration.migration_id} was refused: {exc}")
                raise
            log_error(f"Migration {migration.migration_id} failed: {exc}")
            raise MigrationRunnerError(f"migration {migration.migration_id} failed: {exc}") from exc

    def _load_module(self, migration: MigrationDescriptor) -> ModuleType:
        module_name = f"caramos_ota_migration_{migration.migration_id}"
        spec = importlib.util.spec_from_file_location(module_name, migration.module_path)
        if spec is None or spec.loader is None:
            raise MigrationRunnerError(f"cannot load migration module: {migration.module_path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def _validate_module(self, module: ModuleType, migration: MigrationDescriptor) -> None:
        missing = [name for name in ("DESCRIPTION", "run") if not hasattr(module, name)]
        if missing:
            raise MigrationRunnerError(
                f"migration {migration.migration_id} module missing: {', '.join(missing)}"
            )
        if not callable(getattr(module, "run")):
            raise MigrationRunnerError(f"migration {migration.migration_id} run is not callable")
        if migration.legacy:
            for attribute, expected in (
                ("FROM_VERSION", migration.from_version),
                ("TO_VERSION", migration.to_version),
            ):
                actual = str(getattr(module, attribute, ""))
                if actual != expected:
                    raise MigrationRunnerError(
                        f"migration {migration.migration_id} {attribute} mismatch: {actual!r} vs {expected!r}"
                    )
