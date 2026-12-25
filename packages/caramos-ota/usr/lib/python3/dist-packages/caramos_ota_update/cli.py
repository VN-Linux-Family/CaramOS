"""CLI for the CaramOS OTA migration runner."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from caramos_ota.constants import EXIT_ERROR, EXIT_LATER, EXIT_OK, EXIT_PENDING
from caramos_ota.logging_utils import init_log, log_error, log_info
from caramos_ota.privilege import acquire_lock
from caramos_ota.release import detect_caramos, moved_by_mint, parse_key_value_file
from caramos_ota.release_metadata import PRODUCT_VERSION

from .context import MigrationContext
from .runner import MigrationRunner, MigrationRunnerError, MigrationsLeftForLater, MigrationsPending


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for caramos-ota-update."""

    parser = argparse.ArgumentParser(
        prog="caramos-ota-update",
        description="Run CaramOS version migrations in order.",
    )
    parser.add_argument(
        "--target",
        default=PRODUCT_VERSION,
        help=f"Target CaramOS release to migrate/finalize to (default: {PRODUCT_VERSION}).",
    )
    parser.add_argument(
        "--from",
        dest="from_version",
        help="Override current CaramOS version for testing or controlled recovery.",
    )
    parser.add_argument(
        "--to",
        dest="to_version",
        help="Run only until this version. Defaults to --target when omitted.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the migration path and planned actions without modifying the system.",
    )
    parser.add_argument(
        "--lock-fd",
        type=int,
        help=argparse.SUPPRESS,
    )
    # An automatic update (caramos-ota --auto-upgrade): migrations leave open desktops as they are (context.py).
    parser.add_argument(
        "--unattended",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    # The start that has only the handover's step to do, or does it first (caramos-ota --upgrade --offline).
    parser.add_argument(
        "--only",
        metavar="MIGRATION_ID",
        help=argparse.SUPPRESS,
    )
    return parser


def _read_current_version(override: str | None) -> str:
    """Return the current CaramOS version, honoring an explicit override."""

    if override:
        return override
    release_info = detect_caramos()
    return release_info.version


def _current_release_values() -> dict[str, str]:
    """Best-effort read of /etc/caramos-release for context metadata."""

    release_file = Path("/etc/caramos-release")
    if not release_file.exists():
        return {}
    return parse_key_value_file(release_file)


def main(argv: list[str] | None = None) -> int:
    """Run the migration CLI."""

    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.dry_run:
        init_log()
        acquire_lock(args.lock_fd)
    if moved_by_mint():
        # caramos-ota does not come this far there: a person ran this, or an older caramos-ota.
        log_error("Linux Mint's own tool moved this computer to Mint 27, or began to: no migration runs here")
        print("Error: this CaramOS does not support Linux Mint 27; nothing was changed.", file=sys.stderr)
        return EXIT_ERROR

    try:
        target_version = args.to_version or args.target
        current_version = _read_current_version(args.from_version)
        release_values = _current_release_values()
        context = MigrationContext(
            dry_run=args.dry_run,
            release_values=release_values,
            unattended=args.unattended,
        )
        if args.unattended:
            log_info("Automatic update: open desktops change from their next login")
        runner = MigrationRunner(context=context)
        runner.run(current_version=current_version, target_version=target_version, only=args.only)
    except MigrationsLeftForLater as exc:
        log_info(f"Migration runner stopped at its time limit: {exc}")
        print(f"Stopped at the time limit: {exc}")
        return EXIT_LATER
    except MigrationsPending as exc:
        log_info(f"Migration runner finished; {len(exc.items)} migration(s) wait for the next update")
        for item in exc.items:
            # Without the detail, which is in the log: the Update Center reads "error" or "failed" as a failure.
            print(f"Waiting: {item['id']}: {item['reason']}")
        return EXIT_PENDING
    except MigrationRunnerError as exc:
        log_error(str(exc))
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except SystemExit:
        raise
    except Exception as exc:  # pragma: no cover - defensive CLI boundary.
        log_error(f"Unexpected migration runner failure: {exc}")
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    log_info("Migration runner finished successfully")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
