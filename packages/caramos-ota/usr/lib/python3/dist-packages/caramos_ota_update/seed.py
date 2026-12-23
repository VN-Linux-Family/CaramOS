"""Seed the migration ledger on a system built from packages (design 4.1.2).

A system built from the CaramOS 1.7 packages has neither a migration ledger nor /etc/caramos-release, and caramos-ota
refuses to run without both. caramos-settings-common's postinst therefore runs `caramos-package-helper seed`, which:
- writes the ledger with every timestamp migration marked "superseded by package" (what they did, the packages do)
  and a "seeded" record, which the handover (design 4.5) reads to know the system was built from packages; the same on
  CaramOS 2.0, where no migration is offered anyway (registry.for_this_series);
- then writes /etc/caramos-release.
The ledger comes first: a seed cut between the two writes leaves a seeded ledger without a release file, and the next
run of the postinst (`dpkg --configure -a`) writes the missing file. So "a release file and no ledger" can only be a
1.0.x machine, which caramos-ota's own legacy bootstrap (ledger.bootstrap_ledger) handles: seeding there would mark
migrations it never ran as done.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from caramos_ota import series

from .ledger import MigrationLedgerError, load_ledger, replace_file, save_ledger
from .registry import MigrationDescriptor
from .version_metadata import caramos_release_content

SEED_SOURCE = "superseded-by-package"
# Relative to the root the helper is given (/, or $DPKG_ROOT).
LEDGER_PATH = Path("var/lib/caramos-ota/migrations.json")
RELEASE_PATH = Path("etc/caramos-release")
# Written last by the handover of a 1.x machine to the packages (design 4.5, step 5).
HANDOVER_DONE = Path("var/lib/caramos/handover-done")

SEEDED = "seeded"
RESUMED = "resumed"
LEDGER_EXISTS = "ledger-exists"
RELEASE_FILE_EXISTS = "release-file-exists"


def is_seeded(ledger: dict[str, Any]) -> bool:
    """Whether the ledger was seeded on a system built from packages."""

    return isinstance(ledger.get("seeded"), dict)


def runs_on_packages(ledger: dict[str, Any] | None = None, root: Path = Path("/")) -> bool:
    """Whether the CaramOS packages, not the migrations, look after the machine under `root` (design 4.4, 4.5): its
    ledger was seeded, or the handover wrote its done marker.

    Without `ledger`, the one under `root` is read, and one that cannot be read counts as not seeded. Having the
    packages installed is not the test: a handover cut before its marker has them, and still has steps to run.

    Always, on a series that never had migrations (CaramOS 2.0), whatever the ledger says or if it is lost: nothing of
    the handover starts there.
    """

    if not series.here(root).migrations:
        return True

    if ledger is None:
        try:
            ledger = load_ledger(root / LEDGER_PATH)
        except (MigrationLedgerError, OSError):
            ledger = None
    if ledger is not None and is_seeded(ledger):
        return True
    return os.path.exists(root / HANDOVER_DONE)


def seed_ledger(
    *,
    root: Path,
    product_version: str,
    descriptors: list[MigrationDescriptor],
    by: str,
    now: str,
) -> str:
    """Seed the ledger under `root`, then write its release file; return what was done.

    "seeded": both files written. "resumed": a seeded ledger was there without its release file (a seed cut between
    the two writes), and the release file is written now. "ledger-exists": a ledger is there and nothing is written, also
    one that is damaged: the package that seeds still goes in, or apt would fail at every install from then on.
    "release-file-exists": no ledger but a release file (a 1.0.x machine), and nothing is written.
    Raises SeedPathError, before writing anything, when either path is a symlink or a symlink leads its folder out of
    `root`.
    """

    ledger_path = root / LEDGER_PATH
    release_path = root / RELEASE_PATH
    # Both paths under the same rule, before anything is read or written: neither may be a symlink (a dangling one
    # included: it does not count as "no ledger"), nor sit in a folder that a symlink leads out of the root.
    for path in (ledger_path, release_path):
        _refuse_symlinked(root, path)
    try:
        existing = load_ledger(ledger_path)
    except MigrationLedgerError as error:
        print(f"Warning: {error}; it stays as it is", file=sys.stderr)
        return LEDGER_EXISTS
    if existing is not None:
        if is_seeded(existing) and not os.path.lexists(release_path):
            # The version of the caramos-ota that runs now, not seeded["version"]: if caramos-ota was upgraded between
            # the cut and this run, the release file must not claim the older one. resolve_plan does not look at the
            # version for timestamp migrations, so no migration decision changes.
            _write_release_file(release_path, caramos_release_content(product_version, series.here(root)))
            return RESUMED
        return LEDGER_EXISTS
    if os.path.lexists(release_path):
        return RELEASE_FILE_EXISTS

    # Checked before the ledger is written, so an invalid version leaves nothing behind.
    content = caramos_release_content(product_version, series.here(root))
    ledger = {
        "schema": 1,
        "applied_migrations": [
            {"id": item.migration_id, "applied_at": now, "source": SEED_SOURCE}
            for item in sorted(descriptors, key=lambda item: item.migration_id)
            if not item.legacy
        ],
        "seeded": {"at": now, "by": by, "version": product_version},
    }
    # save_ledger syncs the ledger and its folder: it is on disk before the release file is written.
    save_ledger(ledger, ledger_path)
    _write_release_file(release_path, content)
    return SEEDED


class SeedPathError(RuntimeError):
    """Raised when the ledger or the release file is a symlink, or a symlink leads its folder out of the root."""


def _refuse_symlinked(root: Path, path: Path) -> None:
    if os.path.islink(path):
        raise SeedPathError(f"{path} is a symlink: refusing to seed through it")
    real_root = os.path.realpath(root)
    # realpath resolves every symlink among the folders that exist; those that do not exist yet are taken as named.
    real_parent = os.path.realpath(path.parent)
    if os.path.commonpath([real_root, real_parent]) != real_root:
        raise SeedPathError(f"{path.parent} leads to {real_parent}, outside {root}: refusing to seed there")


def _write_release_file(path: Path, content: str) -> None:
    """Write /etc/caramos-release atomically (a temporary file renamed over it), mode 0644, and durably."""

    path.parent.mkdir(parents=True, exist_ok=True)
    replace_file(path, content.encode("utf-8"), ".caramos-seed")
