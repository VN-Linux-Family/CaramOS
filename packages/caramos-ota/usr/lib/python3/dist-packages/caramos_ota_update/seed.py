"""Seed the migration ledger on a system built from packages (design 4.1.2).

A system built from the CaramOS 1.7 packages has neither a migration ledger nor /etc/caramos-release, and caramos-ota
refuses to run without both. caramos-settings-common's postinst therefore runs `caramos-package-helper seed`, which:
- writes the ledger with every timestamp migration marked "superseded by package" (what they did, the packages do)
  and a "seeded" record, which the handover (design 4.5) reads to know the system was built from packages;
- then writes /etc/caramos-release.
The ledger comes first: a seed cut between the two writes leaves a seeded ledger without a release file, and the next
run of the postinst (`dpkg --configure -a`) writes the missing file. So "a release file and no ledger" can only be a
1.0.x machine, which caramos-ota's own legacy bootstrap (ledger.bootstrap_ledger) handles: seeding there would mark
migrations it never ran as done.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .ledger import load_ledger, save_ledger
from .registry import MigrationDescriptor
from .version_metadata import caramos_release_content

SEED_SOURCE = "superseded-by-package"
# Relative to the root the helper is given (/, or $DPKG_ROOT).
LEDGER_PATH = Path("var/lib/caramos-ota/migrations.json")
RELEASE_PATH = Path("etc/caramos-release")

SEEDED = "seeded"
RESUMED = "resumed"
LEDGER_EXISTS = "ledger-exists"
RELEASE_FILE_EXISTS = "release-file-exists"


def is_seeded(ledger: dict[str, Any]) -> bool:
    """Whether the ledger was seeded on a system built from packages."""

    return isinstance(ledger.get("seeded"), dict)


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
    the two writes), and the release file is written now. "ledger-exists": a ledger is there and nothing is written.
    "release-file-exists": no ledger but a release file (a 1.0.x machine), and nothing is written.
    """

    ledger_path = root / LEDGER_PATH
    release_path = root / RELEASE_PATH
    existing = load_ledger(ledger_path)
    if existing is not None:
        if is_seeded(existing) and not os.path.lexists(release_path):
            _write_release_file(release_path, product_version)
            return RESUMED
        return LEDGER_EXISTS
    if os.path.lexists(release_path):
        return RELEASE_FILE_EXISTS

    # Checked before the ledger is written, so an invalid version leaves nothing behind.
    content = caramos_release_content(product_version)
    ledger = {
        "schema": 1,
        "applied_migrations": [
            {"id": item.migration_id, "applied_at": now, "source": SEED_SOURCE}
            for item in sorted(descriptors, key=lambda item: item.migration_id)
            if not item.legacy
        ],
        "seeded": {"at": now, "by": by, "version": product_version},
    }
    save_ledger(ledger, ledger_path)
    _write_release_file(release_path, product_version, content)
    return SEEDED


def _write_release_file(path: Path, version: str, content: str | None = None) -> None:
    """Write /etc/caramos-release atomically (a temporary file renamed over it), mode 0644."""

    data = (caramos_release_content(version) if content is None else content).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.caramos-seed")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fchmod(handle.fileno(), 0o644)
            os.fsync(handle.fileno())
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except FileNotFoundError:
            pass
        raise
