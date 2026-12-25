"""Durable applied-migration ledger for CaramOS OTA."""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path
from typing import Any

from caramos_ota.constants import STATE_DIR
from caramos_ota.logging_utils import log, now_iso

from .registry import MigrationDescriptor, MigrationRegistryError, max_version, version_le

# Read when a function below is called without a path, not when it is defined: tests move it.
MIGRATION_LEDGER_FILE = STATE_DIR / "migrations.json"


class MigrationLedgerError(RuntimeError):
    """Raised when migration history cannot be loaded safely."""


def _default_ledger() -> dict[str, Any]:
    return {"schema": 1, "applied_migrations": []}


def load_ledger(path: Path | None = None) -> dict[str, Any] | None:
    """Load an existing ledger; return None when no ledger exists yet."""

    path = path or MIGRATION_LEDGER_FILE
    try:
        # Not exists() first: since Python 3.14 it says False for a disk error or a refused access too, and a computer
        # without a ledger is taken for a new one.
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        return None
    except Exception as exc:
        raise MigrationLedgerError(f"cannot read migration ledger {path}: {exc}") from exc
    if not isinstance(raw, dict) or raw.get("schema") != 1:
        raise MigrationLedgerError(f"unsupported migration ledger schema in {path}")
    records = raw.get("applied_migrations")
    if not isinstance(records, list):
        raise MigrationLedgerError(f"migration ledger {path} has invalid applied_migrations")
    seen: set[str] = set()
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise MigrationLedgerError(f"migration ledger {path} contains an invalid record")
        if record["id"] in seen:
            raise MigrationLedgerError(f"migration ledger {path} contains duplicate ID {record['id']}")
        seen.add(record["id"])
    return raw


def save_ledger(ledger: dict[str, Any], path: Path | None = None) -> None:
    """Atomically and durably write migration history.

    The temporary file is synced before it is renamed, and the folder after: on ext4 a new name renamed into place
    without them can come back from a power cut as an empty file, which load_ledger refuses. The seed
    (caramos_ota_update.seed) relies on it: the ledger must be on disk before /etc/caramos-release is written.
    """

    path = path or MIGRATION_LEDGER_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with os.fdopen(open_temporary(temp), "w", encoding="utf-8") as handle:
        json.dump(ledger, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
    os.chmod(path, 0o644)
    fsync_directory(path.parent)


# What fsync of a folder gives on filesystems that cannot sync one (some FUSE filesystems, 9p).
FOLDER_FSYNC_UNSUPPORTED = frozenset((errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP))


def open_temporary(path: Path) -> int:
    """Open a temporary file for writing, never through a symlink: a leftover link there is removed first, and
    O_NOFOLLOW refuses one planted in between. Created 0644 (less the umask; the callers chmod after the rename)."""

    if path.is_symlink():
        path.unlink()
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)


def fsync_directory(path: Path) -> None:
    """Make the renames in a folder durable.

    On a filesystem that cannot fsync a folder (EINVAL, ENOTSUP, EOPNOTSUPP) the file is already written, synced and
    renamed, so that is no failure: only a debug line in the OTA log, when one is open. Any other error raises.
    """

    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in FOLDER_FSYNC_UNSUPPORTED:
            raise
        log("DEBUG", f"cannot fsync folder {path} ({exc.strerror}); its files are written and renamed")
    finally:
        os.close(fd)


def replace_file(path: Path, data: bytes, suffix: str, mtime: float | None = None) -> None:
    """Replace `path` atomically and durably: a temporary file in the same folder (`.<name><suffix>`, opened by
    open_temporary), mode 0644 and synced, renamed over `path` (a symlink there is replaced, never followed), then the
    folder synced. On any failure the temporary file is removed and the old file stays. The folder must exist. mtime:
    the time that the file gets, in seconds; without it, now.

    The seed's /etc/caramos-release and the identity writer's files (caramos_ota_update.seed, .identity) use it."""

    temp = path.with_name(f".{path.name}{suffix}")
    fd = open_temporary(temp)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fchmod(handle.fileno(), 0o644)
            if mtime is not None:
                os.utime(handle.fileno(), (mtime, mtime))
            os.fsync(handle.fileno())
        os.replace(temp, path)
        fsync_directory(path.parent)
    except BaseException:
        try:
            os.unlink(temp)
        except FileNotFoundError:
            pass
        raise


def bootstrap_ledger(
    installed_version: str,
    descriptors: list[MigrationDescriptor],
    *,
    path: Path | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    """Create initial history from legacy version metadata only."""

    existing = load_ledger(path)
    if existing is not None:
        return existing

    legacy = []
    for item in descriptors:
        if not item.legacy:
            continue
        assert item.release is not None
        if version_le(item.release, installed_version):
            legacy.append(item)
    legacy_releases = [item.release for item in descriptors if item.legacy and item.release is not None]
    latest_legacy = max_version(legacy_releases) if legacy_releases else None
    has_timestamps = any(not item.legacy for item in descriptors)
    if latest_legacy and has_timestamps:
        try:
            beyond_legacy = not version_le(installed_version, latest_legacy)
        except MigrationRegistryError as exc:
            raise MigrationLedgerError(str(exc)) from exc
        if beyond_legacy:
            raise MigrationLedgerError(
                "migration ledger is missing on a post-legacy installation; "
                "restore /var/lib/caramos-ota/migrations.json before continuing"
            )

    ledger = _default_ledger()
    ledger["applied_migrations"] = [
        {
            "id": item.migration_id,
            "release": item.release,
            "applied_at": None,
            "source": "legacy-version-bootstrap",
        }
        for item in legacy
    ]
    if persist:
        save_ledger(ledger, path)
    return ledger


def applied_ids(ledger: dict[str, Any]) -> set[str]:
    return {
        str(record["id"])
        for record in ledger.get("applied_migrations", [])
        if isinstance(record, dict) and isinstance(record.get("id"), str)
    }


def mark_applied(
    ledger: dict[str, Any],
    descriptor: MigrationDescriptor,
    *,
    source: str | None = None,
    path: Path | None = None,
) -> None:
    """Record one migration, only after it ran, or when this computer does not need it. source: what the record names
    instead of the migration's manifest (seed.SEED_SOURCE, when a package has the change)."""

    if descriptor.migration_id in applied_ids(ledger):
        return
    record = {
        "id": descriptor.migration_id,
        "applied_at": now_iso(),
        "source": descriptor.source if source is None else source,
    }
    if descriptor.release is not None:
        record["release"] = descriptor.release
    ledger.setdefault("applied_migrations", []).append(record)
    save_ledger(ledger, path)
