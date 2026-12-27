"""Auto-discovered migration metadata for CaramOS OTA."""

from __future__ import annotations

import re
from functools import cmp_to_key

from caramos_ota_update.desktop import applies_here, current_desktop
from caramos_ota_update.ledger import applied_ids, bootstrap_ledger
from caramos_ota_update.registry import (
    MigrationDescriptor,
    MigrationPlan,
    MigrationRegistryError,
    compare_versions,
    discover_migrations,
    for_this_series,
    resolve_plan,
    version_lt,
)

from .constants import EXIT_STATE, TOOL_VERSION
from .release_metadata import (PRODUCT_VERSION, RELEASE_HISTORY, RELEASE_NOTES_EN, RELEASE_NOTES_VI,
                               RELEASE_TITLE_EN, RELEASE_TITLE_VI)
from .errors import OtaError
from .models import Manifest, ReleaseInfo, UpdatePackage

VALID_PACKAGE = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")


def validate_package_name(package: str) -> bool:
    return bool(VALID_PACKAGE.fullmatch(package))


def _ota_error(exc: Exception) -> OtaError:
    return OtaError(f"Error: Invalid bundled migration registry: {exc}", EXIT_STATE)


def load_migration_catalog() -> list[MigrationDescriptor]:
    """The migrations for the series of this computer; none on CaramOS 2.0."""

    try:
        return for_this_series(discover_migrations())
    except MigrationRegistryError as exc:
        raise _ota_error(exc) from exc


def load_migration_versions() -> list[str]:
    """Return discovered releases for compatibility with older callers."""

    versions = {item.release for item in load_migration_catalog() if item.release is not None}
    versions.add(PRODUCT_VERSION)
    return sorted(versions, key=cmp_to_key(compare_versions))


def resolve_update_plan(release_info: ReleaseInfo, *, persist_ledger: bool = True) -> MigrationPlan:
    """Resolve pending migration IDs for one installed release."""

    catalog = load_migration_catalog()
    try:
        ledger = bootstrap_ledger(
            release_info.version,
            catalog,
            persist=persist_ledger,
        )
        return resolve_plan(
            release_info.version,
            applied_ids=applied_ids(ledger),
            target_version=PRODUCT_VERSION,
            descriptors=catalog,
        )
    except Exception as exc:
        raise _ota_error(exc) from exc


def resolve_target_version(current_version: str) -> str | None:
    """Return latest discovered release newer than current version."""

    try:
        return PRODUCT_VERSION if version_lt(current_version, PRODUCT_VERSION) else None
    except Exception as exc:
        raise _ota_error(exc) from exc


def resolve_migration_chain(current_version: str, target_version: str | None = None) -> list[str]:
    """Return discovered release boundaries for compatibility callers."""

    try:
        versions = load_migration_versions()
        target = target_version or PRODUCT_VERSION
        return [
            version
            for version in versions
            if version_lt(current_version, version) and not version_lt(target, version)
        ]
    except Exception as exc:
        if isinstance(exc, OtaError):
            raise
        raise _ota_error(exc) from exc


def _manifest_from_descriptors(
    descriptors: list[MigrationDescriptor],
    release_info: ReleaseInfo,
    target_version: str,
) -> Manifest:
    # Notes of migrations for another desktop (Cinnamon's panel on the Xfce edition) are not shown: the runner
    # skips those migrations here.
    desktop = current_desktop()
    shown = [item for item in descriptors if applies_here(item, desktop)]
    # This version's own notes (release_metadata: a hotfix of CaramOS's programs), when the update brings it.
    own = target_version == PRODUCT_VERSION and bool(RELEASE_NOTES_VI)
    if not shown:
        target_newer = version_lt(release_info.version, target_version)
        own_title = own and target_newer
        return Manifest(
            release=target_version,
            codename=release_info.codename,
            source="packaged CaramOS release metadata",
            min_client_version=TOOL_VERSION if target_newer else None,
            channel=release_info.channel,
            severity="normal" if target_newer else "none",
            size="Thông tin phiên bản" if target_newer else "Không có cập nhật",
            title=(RELEASE_TITLE_VI or "Cập nhật CaramOS") if own_title else (
                "Cập nhật CaramOS" if target_newer else "CaramOS đã được cập nhật"),
            summary=(
                f"Cập nhật thông tin hệ thống từ {release_info.version} lên {target_version}."
                if target_newer
                else "Không có migration mới."
            ),
            release_notes_vi=list(RELEASE_NOTES_VI) if own_title else (
                ["Cập nhật thông tin phiên bản CaramOS."] if target_newer else []),
            release_notes_en=list(RELEASE_NOTES_EN or RELEASE_NOTES_VI) if own_title else (
                ["Update CaramOS release metadata."] if target_newer else []),
            title_en=(RELEASE_TITLE_EN or RELEASE_TITLE_VI or "CaramOS update") if own_title else (
                "CaramOS update" if target_newer else "CaramOS is up to date"),
            summary_en=(
                f"Update the system information from {release_info.version} to {target_version}."
                if target_newer
                else "No new migrations."
            ),
            size_en="Release metadata" if target_newer else "No update",
        )

    for item in descriptors:
        if item.codename != release_info.codename:
            raise OtaError(
                f"Error: Migration codename mismatch from {item.source}: "
                f"{item.codename} vs {release_info.codename}",
                EXIT_STATE,
            )
        if item.channel != release_info.channel:
            raise OtaError(
                f"Error: Migration channel mismatch from {item.source}: "
                f"{item.channel} vs {release_info.channel}",
                EXIT_STATE,
            )

    target_items = [item for item in shown if item.release == target_version]
    # The Update Center leads with the newest change worth telling: housekeeping ("normal", such as freeing
    # disk space) does not take the place of a new feature or an important fix.
    candidates = target_items or shown
    display = ([item for item in candidates if item.severity != "normal"] or candidates)[-1]
    notes_vi: list[str] = []
    notes_en: list[str] = []
    for item in shown:
        label = item.migration_id
        notes_vi.extend(f"{label}: {note}" for note in (item.release_notes_vi or [item.summary]))
        notes_en.extend(f"{label}: {note}" for note in (item.release_notes_en or [item.summary]))
    if own:
        notes_vi.extend(f"{target_version}: {note}" for note in RELEASE_NOTES_VI)
        notes_en.extend(f"{target_version}: {note}" for note in (RELEASE_NOTES_EN or RELEASE_NOTES_VI))
    sizes_en = [item.size_en or item.size for item in shown if item.size_en or item.size]

    return Manifest(
        release=target_version,
        codename=display.codename,
        source=", ".join(item.source for item in shown),
        min_client_version=TOOL_VERSION,
        channel=display.channel,
        # One security fix makes the whole update a security update, which the Update Center says first.
        severity="security" if any(item.severity == "security" for item in shown) else display.severity,
        size=" + ".join(item.size for item in shown if item.size) or "Cập nhật hệ thống",
        title=display.title,
        summary=display.summary,
        release_notes_vi=notes_vi,
        release_notes_en=notes_en,
        title_en=display.title_en,
        summary_en=display.summary_en,
        size_en=" + ".join(sizes_en) or "System update",
    )


def version_entries(current_version: str, target_version: str) -> list[dict[str, object]]:
    """The release_metadata entries an update brings: the versions newer than the computer's, up to the target,
    newest first. The Update Center shows one row for each (caramos_ota_notifier.state.change_rows); the state file
    carries them as "version_entries", in both languages, because the check that writes it runs as root."""

    return [_version_entry(*row) for row in RELEASE_HISTORY
            if version_lt(current_version, row[0]) and not version_lt(target_version, row[0])]


def own_version_entries(version: str) -> list[dict[str, object]]:
    """The entry of exactly this version, or none. Compared as text: a comparison of versions starts dpkg, about 90 times
    for the whole history, and raises on a version that dpkg does not understand."""

    return [_version_entry(*row) for row in RELEASE_HISTORY if row[0] == version]


def _version_entry(version: str, title_vi: str, title_en: str, notes_vi: tuple[str, ...],
                   notes_en: tuple[str, ...]) -> dict[str, object]:
    return {
        "version": version,
        "title": title_vi,
        "title_en": title_en or title_vi,
        "notes": list(notes_vi),
        "notes_en": list(notes_en or notes_vi),
    }


def version_only_update(current_version: str, target_version: str) -> UpdatePackage:
    """The update item of a version with nothing to change on this edition but its number (a hotfix of CaramOS's own
    programs, docs/release-version-tracking.md); the Update Center words it (caramos_ota_notifier.state)."""

    return UpdatePackage(
        name="CaramOS release metadata",
        current_version=current_version,
        available_version=target_version,
        description="Update CaramOS release metadata to packaged target.",
        required=True,
    )


def manifest_for_plan(plan: MigrationPlan, release_info: ReleaseInfo) -> Manifest:
    return _manifest_from_descriptors(plan.migrations, release_info, plan.target_version)


def parse_manifest(release_info: ReleaseInfo) -> Manifest:
    plan = resolve_update_plan(release_info)
    return manifest_for_plan(plan, release_info)


def load_migration_manifest(target_version: str, release_info: ReleaseInfo) -> Manifest:
    """Aggregate pending migration metadata for compatibility callers."""

    if target_version != PRODUCT_VERSION:
        raise OtaError(
            f"Error: Requested target {target_version} does not match packaged target {PRODUCT_VERSION}",
            EXIT_STATE,
        )
    return parse_manifest(release_info)
